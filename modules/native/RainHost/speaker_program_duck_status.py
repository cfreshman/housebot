"""Read-only numeric direct playback fixture status. Import has no volume effects."""
import importlib.util,pathlib,json
p=pathlib.Path.home()/'housebot-group-speaker/speaker-program-duck.py';s=importlib.util.spec_from_file_location('native_duck',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
idx=m.physical_route();rows=m.select_program(m.rows(m.call,'sink-inputs'),idx);print(json.dumps({'physicalIndex':idx,'programs':[{'id':x['index'],'name':m.exact_program(x['properties']),'raw':m.raw(x)} for x in rows]}))
