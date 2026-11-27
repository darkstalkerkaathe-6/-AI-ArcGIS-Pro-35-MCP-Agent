"""Call an installed local Pro MCP tool; JSON file arguments avoid shell quoting."""
import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main(tool,arguments,output):
    params=StdioServerParameters(command=sys.executable,args=[str(Path(__file__).with_name('server.py'))],env=dict(os.environ))
    async with stdio_client(params) as (r,w):
        async with ClientSession(r,w) as client:
            await client.initialize()
            result=await client.call_tool(tool,arguments)
            texts=[b.text for b in result.content if b.type=='text']
            payload={'is_error':bool(result.isError),'content':texts}
            if not result.isError and len(texts)==1:
                try: payload['result']=json.loads(texts[0])
                except ValueError: pass
            if output:
                target=Path(output); target.parent.mkdir(parents=True,exist_ok=True)
                target.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps(payload,ensure_ascii=True,indent=2))
            if result.isError: raise RuntimeError('MCP tool returned an error')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('tool')
    parser.add_argument('--args',help='UTF-8 JSON file')
    parser.add_argument('--output')
    args=parser.parse_args()
    data=json.loads(Path(args.args).read_text(encoding='utf-8-sig')) if args.args else {}
    asyncio.run(asyncio.wait_for(main(args.tool,data,args.output),timeout=660))
