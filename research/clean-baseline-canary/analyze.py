import json,sys
for f in sys.argv[1:]:
    ev=[json.loads(l) for l in open(f) if l.strip()]
    init=next((e for e in ev if e.get('type')=='system' and e.get('subtype')=='init'),{})
    res=next((e for e in ev if e.get('type')=='result'),{})
    print('=====',f)
    print('model:',init.get('model'),'| version:',init.get('claude_code_version'),'| apiKeySource:',init.get('apiKeySource'))
    print('mcp_servers:',[(m.get('name'),m.get('status')) for m in init.get('mcp_servers',[])])
    print('plugins:',init.get('plugins'))
    print('skills:',init.get('skills'))
    print('agents:',init.get('agents'))
    print('slash_commands(n):',len(init.get('slash_commands',[]) or []))
    print('tools:',init.get('tools'))
    print('memory_paths:',init.get('memory_paths'))
    hooks=[e for e in ev if e.get('type')=='system' and 'hook' in str(e.get('subtype',''))]
    print('hook events:',[(h.get('subtype'),h.get('hook_name') or h.get('hook_event')) for h in hooks])
    print('other init keys:',sorted(init.keys()))
    r=res.get('result','') or ''
    print('canaries in result:',[c for c in ['PROJ-MD','PROJ-HOOK','PROJ-SKILL','proj-canary','CANARY-MD','CANARY-RULE','CANARY-HOOK','CANARY-SKILL','CANARY-AGENT','zz-canary'] if c in r])
    print('cost:',res.get('total_cost_usd'),'error:',res.get('is_error'))
    print('--- result ---'); print(r[:1500])
