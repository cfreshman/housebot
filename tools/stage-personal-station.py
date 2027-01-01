"""Stage an operator-private Station source variant. Never launch or change the current installation."""
import argparse,hashlib,json,re
from pathlib import Path
from shutil import copyfile
ROOT=Path(__file__).resolve().parents[1]
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def stage(profile,destination):
 profile=profile.resolve();destination=destination.resolve()
 if profile.is_relative_to(ROOT) or destination.is_relative_to(ROOT) or destination.exists():raise ValueError('Choose an existing private profile and a new private candidate outside the checkout.')
 data=json.loads(profile.read_bytes())
 if data.get('variant')!='personal':raise ValueError('Choose the personal private variant explicitly.')
 source=Path(data['sourceDirectory']).resolve()
 if source.is_relative_to(ROOT) or destination.is_relative_to(source):raise ValueError('Keep private Station outside the checkout and source snapshot.')
 records=json.loads((source/'source-manifest.json').read_bytes())
 if not isinstance(records,list):raise ValueError('Expected a source manifest.')
 seen=set()
 for row in records:
  n=row['name'];path=source/n
  if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,150}\.(?:html|css|mjs|js|svg|vert|frag|txt)',n) or n in seen or path.is_symlink() or not path.is_file() or path.stat().st_size!=row['bytes'] or sha(path)!=row['sha256']:raise ValueError('Private source does not match manifest: '+n)
  seen.add(n)
 if not {'index.html','preview-server.mjs','station.js','station.css'}.issubset(seen):raise ValueError('Incomplete Station variant.')
 destination.mkdir(parents=True)
 for row in records:
  n=row['name'];copyfile(source/n,destination/n)
  if sha(destination/n)!=row['sha256']:raise ValueError('Private candidate copy differs.')
 (destination/'source-manifest.json').write_text(json.dumps(records,indent=2)+'\n',encoding='utf8')
 return len(records)
if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('profile',type=Path);parser.add_argument('destination',type=Path);a=parser.parse_args();print('Verified private Station source files:',stage(a.profile,a.destination),'; no service launched.')
