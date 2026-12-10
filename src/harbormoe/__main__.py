import argparse
import json
from pathlib import Path

from .console.routes import Console
from .console.service import serve
from .diagnostics.service import benchmark, replay, sweep


def main(argv=None):
    arguments = argparse.ArgumentParser(description='Sparse expert routing replay console')
    arguments.add_argument('--db',type=Path,default=Path('wharf.db'))
    actions = arguments.add_subparsers(dest='command',required=True)
    actions.add_parser('demo')
    call = actions.add_parser('probe')
    call.add_argument('method',choices=['GET','POST'])
    call.add_argument('route')
    call.add_argument('payload',type=Path,nargs='?')
    for name in ('bench','fuzz','sweep'):
        command = actions.add_parser(name)
        command.add_argument('--size',type=int,default=250)
        command.add_argument('--seed',type=int,default=190)
        command.add_argument('--passes',type=int,default=6)
    supervisor = actions.add_parser('serve')
    supervisor.add_argument('--port',type=int,default=21284)
    supervisor.add_argument('--bind',default='127.0.0.1')
    args = arguments.parse_args(argv)
    if args.command=='serve':
        serve(args.db,args.port,args.bind)
        return 0
    console = Console(args.db)
    code = 200
    try:
        if args.command=='demo':
            value = console.demo()
        elif args.command=='probe':
            payload = json.loads(args.payload.read_text(encoding='utf-8')) if args.payload else {}
            code,value = console.act(args.method,args.route,payload)
        else:
            output = {'bench':benchmark,'fuzz':replay,'sweep':sweep}[args.command]
            value = output(args.size,args.seed,args.passes)
            if value.get('equal') is False:
                code = 400
    except (ValueError,OSError) as exc:
        code,value = 400,{'status':'invalid','detail':str(exc)}
    print(json.dumps(value,allow_nan=False,sort_keys=True,ensure_ascii=False))
    return int(code>=400)


if __name__=='__main__':
    raise SystemExit(main())
