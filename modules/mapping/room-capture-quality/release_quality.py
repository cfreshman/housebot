from pathlib import Path
P=Path(__file__).resolve().parent
source=(P.parent/'room-capture-20261231'/'static.py').read_text()
# A client-only release. The owner entry, capture store, pairing, and signals are untouched.
source=source.replace("names=['room-capture-transfer.mjs','capture-signals.mjs','room-capture.mjs','app.mjs']","names=['capture-quality.mjs','room-capture.mjs']")
source=source.replace("allnames=names+['publisher-entry.mjs','room-capture-store.mjs']","allnames=names+['app.mjs','room-capture-transfer.mjs','capture-signals.mjs','publisher-entry.mjs','room-capture-store.mjs']")
source=source.replace('2385cf9f55dd1808c6324755c5288c8fb7a6448832149cd9845f20f7ee9b9a81','41847880bee400aa0156c292333d34616d8b9eebf2bceaa13e6ab711d68fc0ca')
source=source.replace("assert digest(P/'live/app.mjs')==old","""prior=read(P.parent/'room-capture-20261231/release.json')['files']
    assert prior['room-capture.mjs']==old and all(prior[k]==v for k,v in files.items() if k not in names)
    assert all(digest(P.parent/'housebot-app-stage'/k)==prior[k] for k in ['publisher-entry.mjs','room-capture-store.mjs'])
    assert https('app.mjs')==prior['app.mjs']""")
source=source.replace("post['app.mjs']","post['room-capture.mjs']").replace("root/'app.mjs'","root/'room-capture.mjs'").replace("before['app.mjs']","before['room-capture.mjs']").replace("install('app.mjs'","install('room-capture.mjs'").replace("before-app.mjs","before-room-capture.mjs")
source=source.replace("https('app.mjs')==old","https('room-capture.mjs')==old").replace("P/'box-result.json'","P.parent/'room-capture-20261231/box-result.json'")
source=source.replace('beforePublisher=pc,beforeApp=old','beforeClient=old')
(P/'static.py').write_text(source)

