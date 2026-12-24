"""Exercise the actual OpenDSS stdio server and its native engine on a two-file feeder."""
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    with tempfile.TemporaryDirectory() as folder:
        master, line = (Path(folder) / n for n in ("Master.dss", "line.dss"))
        master.write_text("Clear\nNew Circuit.feeder bus1=source basekv=12.47 pu=1.0\n"
                          "Redirect line.dss\nNew Load.demand bus1=sink kV=12.47 kW=500 kvar=100\n"
                          "Set voltagebases=[12.47]\nCalcVoltageBases\n")
        def edit(r):
            line.write_text(f"New Line.feeder bus1=source bus2=sink phases=3 r1={r} x1=0.1 r0={r} x0=0.1 c1=0 c0=0 length=1 units=km\n")
        edit(5)
        params = StdioServerParameters(command=sys.executable, args=["-m","powermcp","run","opendss"],
                                       env={**os.environ, "POWERIO_MCP_ALLOWED_ROOTS": folder})
        async with stdio_client(params) as (r,w), ClientSession(r,w) as session:
            await session.initialize()
            names = {t.name for t in (await session.list_tools()).tools}
            assert "compile_opendss_file" in names
            async def call(name, args=None, success=True):
                res = await session.call_tool(name, args or {})
                data = json.loads(res.content[0].text)
                assert data["success"] is success, (name, data)
                return data.get("payload") if success else data.get("error")
            async def read():
                await call("solve_snapshot")
                return await call("get_voltage_mag_ln_nodes_records")
            opts = {"dss_file":str(master), "watch_files":["line.dss"]}
            await call("compile_opendss_file", opts)
            before = await read()
            assert (await call("compile_opendss_file", {"dss_file": str(master)}))["skipped"]
            line.unlink()
            await call("compile_opendss_file", {"dss_file": str(master)}, False)
            blocked = await call("solve_snapshot", success=False)
            edit(12)
            assert not (await call("compile_opendss_file", {"dss_file": str(master)}))["skipped"]
            after = await read()
            await call("clear_all_opendss_memory")
            await call("compile_opendss_file", opts)
            clean = await read()
            assert before != after and after == clean, (before, after, clean)
            print(json.dumps({"missing_input_solve":blocked, "before":before,"restored":after,
                              "fresh_compile_matches":True}, indent=2))


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(main(), timeout=135))
