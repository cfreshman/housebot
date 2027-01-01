import {spawnSync} from 'node:child_process'

// One runtime choice for the installer, service, and portable test suite.
export const python=process.env.PYTHON||(process.platform==='win32'?'python':'python3')
export function pythonInfo(){
 const result=spawnSync(python,['-I','-B','-c',
    'import sys,sqlite3,json; print(json.dumps({"version":sys.version.split()[0],"sqlite":sqlite3.sqlite_version}))'],
    {encoding:'utf8',windowsHide:true})
 if(result.status!==0)throw Error('Install Python 3.12 with sqlite3, or set PYTHON to its executable.')
 return JSON.parse(result.stdout)
}
