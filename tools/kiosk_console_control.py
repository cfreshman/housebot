"""Documented Windows console controls for an exactly identified isolated owner.
Inspection is read-only. Interrupt is used only by the narrow reviewed owner
transaction and refuses any console membership beyond its verified pair.
"""
import ctypes,json,os,sys,time
k=ctypes.WinDLL('kernel32',use_last_error=True)
def console_members(pid,interrupt=False,expected=()):
    k.FreeConsole() # detaches this short-lived probe only
    if not k.AttachConsole(pid):raise OSError(ctypes.get_last_error(),'AttachConsole failed')
    try:
        arr=(ctypes.c_ulong*64)();n=k.GetConsoleProcessList(arr,len(arr))
        if n<=0 or n>len(arr):raise OSError('Unverified console membership')
        members=set(arr[:n])-{os.getpid()}
        if interrupt:
            if members!=set(expected) or len(members)!=2:raise ValueError('Console membership changed or unrelated process present')
            if not k.SetConsoleCtrlHandler(None,True):raise OSError(ctypes.get_last_error(),'Exclude probe from CTRL+C failed')
            if not k.GenerateConsoleCtrlEvent(0,0):raise OSError(ctypes.get_last_error(),'Ordinary CTRL+C failed')
            time.sleep(.25)
        return sorted(members)
    finally:k.FreeConsole()
if __name__=='__main__':
    if len(sys.argv)<3 or sys.argv[1] not in ('inspect','interrupt'):raise SystemExit('Exact console owner required')
    kind=sys.argv[1];pid=int(sys.argv[2]);expected=list(map(int,sys.argv[3:]));print(json.dumps({'members':console_members(pid,kind=='interrupt',expected),'signal':kind=='interrupt'}))
