using System.Collections.Concurrent;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json;

[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumeratorCom {}
[ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceEnumerator {
    [PreserveSig]int EnumAudioEndpoints(int flow,uint mask,out IMMDeviceCollection collection);
    [PreserveSig]int GetDefaultAudioEndpoint(int flow,int role,out IMMDevice device);
    [PreserveSig]int GetDevice([MarshalAs(UnmanagedType.LPWStr)]string id,out IMMDevice device);
    [PreserveSig]int RegisterEndpointNotificationCallback(IntPtr callback);
    [PreserveSig]int UnregisterEndpointNotificationCallback(IntPtr callback);
}
[ComImport, Guid("0BD7A1BE-7A1A-44DB-8397-CC5392387B5E"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceCollection {
    [PreserveSig]int GetCount(out uint count);
    [PreserveSig]int Item(uint i,out IMMDevice device);
}
[ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDevice {
    [PreserveSig]int Activate(ref Guid iid,uint clsctx,IntPtr activation,[MarshalAs(UnmanagedType.IUnknown)]out object instance);
    [PreserveSig]int OpenPropertyStore(uint access,out IPropertyStore store);
    [PreserveSig]int GetId([MarshalAs(UnmanagedType.LPWStr)]out string id);
    [PreserveSig]int GetState(out uint state);
}
[StructLayout(LayoutKind.Sequential)]struct PropertyKey {public Guid fmtid;public uint pid;}
[StructLayout(LayoutKind.Explicit,Size=24)]struct PropVariant {[FieldOffset(0)]public ushort vt;[FieldOffset(8)]public IntPtr ptr;}
[ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IPropertyStore {
    [PreserveSig]int GetCount(out uint count);
    [PreserveSig]int GetAt(uint i,out PropertyKey key);
    [PreserveSig]int GetValue(ref PropertyKey key,out PropVariant value);
    [PreserveSig]int SetValue(ref PropertyKey key,ref PropVariant value);
    [PreserveSig]int Commit();
}
[StructLayout(LayoutKind.Sequential,Pack=2)]struct WaveFormat {public ushort tag,channels;public uint rate,avgBytes;public ushort align,bits,cbSize;}
[ComImport, Guid("1CB9AD4C-DBFA-4c32-B178-C2F568A703B2"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioClient {
    [PreserveSig]int Initialize(int mode,uint flags,long bufferDuration,long periodicity,IntPtr format,IntPtr sessionGuid);
    [PreserveSig]int GetBufferSize(out uint frames);
    [PreserveSig]int GetStreamLatency(out long latency);
    [PreserveSig]int GetCurrentPadding(out uint padding);
    [PreserveSig]int IsFormatSupported(int mode,IntPtr format,out IntPtr closest);
    [PreserveSig]int GetMixFormat(out IntPtr format);
    [PreserveSig]int GetDevicePeriod(out long defaultPeriod,out long minimumPeriod);
    [PreserveSig]int Start();
    [PreserveSig]int Stop();
    [PreserveSig]int Reset();
    [PreserveSig]int SetEventHandle(IntPtr handle);
    [PreserveSig]int GetService(ref Guid iid,[MarshalAs(UnmanagedType.IUnknown)]out object service);
}

[ComImport, Guid("C8ADBD64-E71E-48a0-A4DE-185C395CD317"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioCaptureClient {
    [PreserveSig]int GetBuffer(out IntPtr data,out uint frames,out uint flags,out ulong devicePosition,out ulong qpcPosition);
    [PreserveSig]int ReleaseBuffer(uint frames);
    [PreserveSig]int GetNextPacketSize(out uint frames);
}
[ComImport, Guid("BFA971F1-4D5E-40BB-935E-967039BFBEE4"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioSessionManager2 {
 [PreserveSig]int GetAudioSessionControl(ref Guid id,uint flags,out IntPtr control);
 [PreserveSig]int GetSimpleAudioVolume(ref Guid id,uint flags,out IntPtr volume);
 [PreserveSig]int GetSessionEnumerator(out IAudioSessionEnumerator sessions);
 [PreserveSig]int RegisterSessionNotification(IAudioSessionNotification notification);
 [PreserveSig]int UnregisterSessionNotification(IAudioSessionNotification notification);
}
[ComImport, Guid("E2F5BB11-0570-40CA-ACDD-3AA01277DEE8"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioSessionEnumerator {
 [PreserveSig]int GetCount(out int count);
 [PreserveSig]int GetSession(int index,out IAudioSessionControl session);
}
[ComImport, Guid("F4B1A599-7266-4319-A8CA-E70ACB11E8CD"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioSessionControl {
 [PreserveSig]int GetState(out int state);
 [PreserveSig]int GetDisplayName(out IntPtr name);
 [PreserveSig]int SetDisplayName(IntPtr name,IntPtr context);
 [PreserveSig]int GetIconPath(out IntPtr name);
 [PreserveSig]int SetIconPath(IntPtr name,IntPtr context);
 [PreserveSig]int GetGroupingParam(out Guid group);
 [PreserveSig]int SetGroupingParam(ref Guid group,IntPtr context);
 [PreserveSig]int RegisterAudioSessionNotification(IAudioSessionEvents events);
 [PreserveSig]int UnregisterAudioSessionNotification(IAudioSessionEvents events);
}
[ComImport, Guid("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioSessionControl2 {
 [PreserveSig]int GetState(out int state);
 [PreserveSig]int GetDisplayName(out IntPtr name);
 [PreserveSig]int SetDisplayName(IntPtr name, IntPtr context);
 [PreserveSig]int GetIconPath(out IntPtr name);
 [PreserveSig]int SetIconPath(IntPtr name, IntPtr context);
 [PreserveSig]int GetGroupingParam(out Guid grouping);
 [PreserveSig]int SetGroupingParam(ref Guid grouping, IntPtr context);
 [PreserveSig]int RegisterAudioSessionNotification(IntPtr notification);
 [PreserveSig]int UnregisterAudioSessionNotification(IntPtr notification);
 [PreserveSig]int GetSessionIdentifier(out IntPtr id);
 [PreserveSig]int GetSessionInstanceIdentifier(out IntPtr id);
 [PreserveSig]int GetProcessId(out uint pid);
 [PreserveSig]int IsSystemSoundsSession();
 [PreserveSig]int SetDuckingPreference([MarshalAs(UnmanagedType.Bool)]bool optOut);
}
[Guid("641DD20B-4D41-49CC-ABA3-174B9477BB08"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioSessionNotification {
 [PreserveSig]int OnSessionCreated(IAudioSessionControl session);
}
[Guid("24918ACC-64B3-37C1-8CA9-74A66E9957A8"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioSessionEvents {
 [PreserveSig]int OnDisplayNameChanged(IntPtr name,IntPtr context);
 [PreserveSig]int OnIconPathChanged(IntPtr path,IntPtr context);
 [PreserveSig]int OnSimpleVolumeChanged(float volume,[MarshalAs(UnmanagedType.Bool)]bool mute,IntPtr context);
 [PreserveSig]int OnChannelVolumeChanged(uint count,IntPtr volumes,uint changed,IntPtr context);
 [PreserveSig]int OnGroupingParamChanged(IntPtr group,IntPtr context);
 [PreserveSig]int OnStateChanged(int state);
 [PreserveSig]int OnSessionDisconnected(int reason);
}
[ComVisible(true),ClassInterface(ClassInterfaceType.None)]
sealed class SessionEvents : IAudioSessionEvents {
 readonly Action changed;public SessionEvents(Action change){changed=change;}
 public int OnDisplayNameChanged(IntPtr a,IntPtr b)=>0;
 public int OnIconPathChanged(IntPtr a,IntPtr b)=>0;
 public int OnSimpleVolumeChanged(float a,bool b,IntPtr c)=>0;
 public int OnChannelVolumeChanged(uint a,IntPtr b,uint c,IntPtr d)=>0;
 public int OnGroupingParamChanged(IntPtr a,IntPtr b){changed();return 0;}
 public int OnStateChanged(int state){changed();return 0;}
 public int OnSessionDisconnected(int reason){changed();return 0;}
}
[ComVisible(true),ClassInterface(ClassInterfaceType.None)]
sealed class SessionWatcher : IAudioSessionNotification {
 readonly object gate=new();readonly List<IAudioSessionControl> pending=new();long revision=0;
 public long Revision=>Interlocked.Read(ref revision);
 public void Changed()=>Interlocked.Increment(ref revision);
 public int OnSessionCreated(IAudioSessionControl session){lock(gate){pending.Add(session);Changed();}return 0;}
 public IAudioSessionControl[] Drain(){lock(gate){var items=pending.ToArray();pending.Clear();return items;}}
}
[ComImport, Guid("C02216F6-8C67-4B5B-9D00-D008E73E0064"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioMeterInformation {[PreserveSig]int GetPeakValue(out float peak);}
sealed class IdleTimeline {
 long revision=-1;ulong idleStart=0,lastEnd=0;
 public void Revoke(){idleStart=lastEnd=0;revision=-1;}
 public (ulong Start,ulong End)? Offer(long r,ulong now,bool qualified){
    if(!qualified){Revoke();return null;}
    if(revision!=r||lastEnd==0||now<lastEnd||now-lastEnd>2_000_000){idleStart=now;revision=r;}
    lastEnd=now;return (idleStart,now);
 }
}
sealed class EndpointIdleWitness : IDisposable {
 readonly IMMDevice device;readonly IAudioSessionManager2 manager;readonly IAudioMeterInformation meter;
 readonly SessionWatcher watcher=new();readonly List<(IAudioSessionControl,SessionEvents)> known=new();
 readonly IdleTimeline timeline=new();bool registered=false,failed=false;
 static void Check(int hr){if(hr<0)Marshal.ThrowExceptionForHR(hr);}
 static ulong Qpc100()=>checked((ulong)((decimal)Stopwatch.GetTimestamp()*10_000_000/Stopwatch.Frequency));
 public EndpointIdleWitness(IMMDevice dev){
    device=dev;Guid sid=new("BFA971F1-4D5E-40BB-935E-967039BFBEE4"),mid=new("C02216F6-8C67-4B5B-9D00-D008E73E0064");
    Check(dev.Activate(ref sid,23,IntPtr.Zero,out object so));manager=(IAudioSessionManager2)so;
    Check(dev.Activate(ref mid,23,IntPtr.Zero,out object mo));meter=(IAudioMeterInformation)mo;
    Check(manager.RegisterSessionNotification(watcher));registered=true;
    Check(manager.GetSessionEnumerator(out var list));try{Check(list.GetCount(out int count));for(int i=0;i<count;i++){Check(list.GetSession(i,out var session));watcher.OnSessionCreated(session);}}finally{Marshal.ReleaseComObject(list);}
 }
 public void Revoke()=>timeline.Revoke();
 public (ulong Start,ulong End)? Observe(bool noPackets){
    try{
       foreach(var s in watcher.Drain()){var cb=new SessionEvents(watcher.Changed);Check(s.RegisterAudioSessionNotification(cb));known.Add((s,cb));}
       var r=watcher.Revision;Check(device.GetState(out uint state));Check(meter.GetPeakValue(out float peak));int self=0,other=0;
       foreach(var (s,_) in known){Check(s.GetState(out int activity));if(activity==1){if(s is IAudioSessionControl2 sc&&sc.GetProcessId(out uint pid)==0&&pid==Environment.ProcessId)self++;else other++;}else if(activity!=0&&activity!=2)other++;}
       ulong now=Qpc100();
       return timeline.Offer(r,now,!failed&&noPackets&&state==1&&other==0&&self>0&&peak==0&&r==watcher.Revision);
    }catch{failed=true;Revoke();return null;}
 }
 public void Dispose(){if(registered)manager.UnregisterSessionNotification(watcher);foreach(var (s,cb) in known){try{s.UnregisterAudioSessionNotification(cb);}catch{}}Marshal.ReleaseComObject(meter);Marshal.ReleaseComObject(manager);}
}
sealed record NativeFormat(int Rate,int Channels,int Bits,int ValidBits,uint ChannelMask,string Subtype,int Align,int Tag);
static class Program {
    static readonly Guid AudioClientId=new("1CB9AD4C-DBFA-4c32-B178-C2F568A703B2"),CaptureClientId=new("C8ADBD64-E71E-48a0-A4DE-185C395CD317");
    static readonly Guid FloatSubtype=new("00000003-0000-0010-8000-00AA00389B71"),PcmSubtype=new("00000001-0000-0010-8000-00AA00389B71");
    const uint LOOPBACK=0x00020000, EVENTCALLBACK=0x00040000, SILENT=2;
    static void Check(int hr){if(hr<0)Marshal.ThrowExceptionForHR(hr);}
    static string Id(IMMDevice d){Check(d.GetId(out string id));return id;}
    static IAudioClient Client(IMMDevice d){var iid=AudioClientId;Check(d.Activate(ref iid,23,IntPtr.Zero,out object o));return (IAudioClient)o;}
    static IMMDevice ExactRender(IMMDeviceEnumerator e,string uid) {
       // Enumerate only active render endpoints. Never accept microphone UID,
       // nor silently fall back to the system default or a different endpoint.
       Check(e.EnumAudioEndpoints(0,1,out var list));
       try{Check(list.GetCount(out uint c));for(uint i=0;i<c;i++){
          Check(list.Item(i,out var d));
          if(StringComparer.OrdinalIgnoreCase.Equals(Id(d),uid)){Check(d.GetState(out uint state));if(state==1)return d;}
          Marshal.ReleaseComObject(d);
       }}finally{Marshal.ReleaseComObject(list);}
       throw new InvalidOperationException("Exact enrolled active render endpoint is unavailable");
    }
    static NativeFormat Parse(IntPtr p) {
       var f=Marshal.PtrToStructure<WaveFormat>(p);
       if(f.rate<8000||f.rate>192000||f.channels<1||f.channels>8)throw new InvalidDataException("unsupported mix shape");
       Guid subtype=f.tag==3?FloatSubtype:f.tag==1?PcmSubtype:Guid.Empty;
       int valid=f.bits;uint mask=0;
       if(f.tag==0xfffe&&f.cbSize>=22){
           valid=unchecked((ushort)Marshal.ReadInt16(p,18));mask=unchecked((uint)Marshal.ReadInt32(p,20));
           subtype=Marshal.PtrToStructure<Guid>(p+24);
       }
       if(subtype!=FloatSubtype&&subtype!=PcmSubtype)throw new InvalidDataException("unsupported mix subtype");
       if(subtype==FloatSubtype&&f.bits!=32)throw new InvalidDataException("unsupported float container");
       if(subtype==PcmSubtype&&f.bits!=16&&f.bits!=24&&f.bits!=32)throw new InvalidDataException("unsupported PCM container");
       if(valid<1||valid>f.bits||f.align!=f.channels*((f.bits+7)/8))throw new InvalidDataException("invalid native mix layout");
       return new((int)f.rate,f.channels,f.bits,valid,mask,subtype==FloatSubtype?"ieee-float":"pcm",f.align,f.tag);
    }
    static object Header(string uid,NativeFormat f,long period,long latency) => new {
       type="physical-playback-pcm",source="wasapi-loopback",endpointUid=uid,format="f32le",rate=f.Rate,channels=f.Channels,
       nativeBits=f.Bits,nativeValidBits=f.ValidBits,nativeTag=f.Tag,nativeSubtype=f.Subtype,channelMask=f.ChannelMask,
       devicePeriodMs=period/10000.0,streamLatencyMs=latency/10000.0,packetHeader="u64 devicePositionFrames,u64 qpcPosition100ns,u32 frames,u32 flags",idleControlProtocol="wasapi-render-idle-qpc-v1",
       clockBasis="WASAPI endpoint device frames and QPC 100ns; not acoustic emission time"
    };
    static float[] Decode(byte[] data,int frames,NativeFormat f) {
       var result=new float[checked(frames*f.Channels)];
       if(data.Length!=checked(frames*f.Align))throw new InvalidDataException("native packet length");
       if(f.Subtype=="ieee-float"){Buffer.BlockCopy(data,0,result,0,data.Length);for(int i=0;i<result.Length;i++)if(!float.IsFinite(result[i]))throw new InvalidDataException("nonfinite PCM");return result;}
       int bytes=f.Bits/8;double scale=Math.Pow(2,f.Bits-1);
       for(int i=0;i<result.Length;i++){int at=i*bytes;int v=bytes switch{2=>BitConverter.ToInt16(data,at),3=>(data[at]|data[at+1]<<8|(sbyte)data[at+2]<<16),4=>BitConverter.ToInt32(data,at),_=>throw new InvalidDataException("container")};result[i]=(float)(v/scale);}
       return result;
    }
    static int Describe(IMMDeviceEnumerator e,string uid) {
       var d=ExactRender(e,uid);try{var a=Client(d);try{Check(a.GetMixFormat(out var p));try{var f=Parse(p);Check(a.GetDevicePeriod(out long period,out _));Console.WriteLine(JsonSerializer.Serialize(Header(Id(d),f,period,0)));return 0;}finally{Marshal.FreeCoTaskMem(p);}}finally{Marshal.ReleaseComObject(a);}}finally{Marshal.ReleaseComObject(d);}
    }
    static int Capture(IMMDeviceEnumerator e,string uid) {
       var d=ExactRender(e,uid); var a=Client(d);IAudioCaptureClient? cap=null;bool started=false,done=false;
       Console.CancelKeyPress+=(s,v)=>{v.Cancel=true;done=true;};
       try{
          Check(a.GetMixFormat(out var p)); NativeFormat f;
          try{f=Parse(p);Check(a.Initialize(0,LOOPBACK|EVENTCALLBACK,0,0,p,IntPtr.Zero));}finally{Marshal.FreeCoTaskMem(p);}
          using var ev=new EventWaitHandle(false,EventResetMode.AutoReset);
          Check(a.SetEventHandle(ev.SafeWaitHandle.DangerousGetHandle()));
          var iid=CaptureClientId;Check(a.GetService(ref iid,out object obj));cap=(IAudioCaptureClient)obj;
          Check(a.GetDevicePeriod(out long period,out _));Check(a.GetStreamLatency(out long latency));
          using var stdout=Console.OpenStandardOutput();using var writer=new BinaryWriter(stdout);
          byte[] h=System.Text.Encoding.UTF8.GetBytes(JsonSerializer.Serialize(Header(Id(d),f,period,latency))+"\n");
          writer.Write(h);writer.Flush();
          Check(a.Start());started=true;
          EndpointIdleWitness? idle=null;try{idle=new EndpointIdleWitness(d);}catch{}
          using var idleOwner=idle;
          bool idlePublished=false;
          while(!done){
             // Idle endpoint can provide no loopback packets: do not synthesize
             // silent PCM or report a false timestamp. Read only real packets.
             ev.WaitOne(20);Check(cap.GetNextPacketSize(out uint size));
             var witness=idle?.Observe(size==0);
             if(witness is { } iv){writer.Write(iv.Start);writer.Write(iv.End);writer.Write(0U);writer.Write(0x80000000U);writer.Flush();idlePublished=true;}
             else if(idlePublished){writer.Write(0UL);writer.Write(0UL);writer.Write(0U);writer.Write(0x80000001U);writer.Flush();idlePublished=false;}
             while(size>0){
                idle?.Revoke();
                Check(cap.GetBuffer(out IntPtr ptr,out uint n,out uint flags,out ulong devicePos,out ulong qpcPos));
                float[] frame;
                try{
                   if(n==0||n>f.Rate*2)throw new InvalidDataException("unexpected packet frames");
                   if((flags&SILENT)!=0)frame=new float[checked((int)n*f.Channels)];
                   else{if(ptr==IntPtr.Zero)throw new InvalidDataException("missing nonsilent packet");byte[] data=new byte[checked((int)n*f.Align)];Marshal.Copy(ptr,data,0,data.Length);frame=Decode(data,(int)n,f);}
                }finally{Check(cap.ReleaseBuffer(n));}
                // Release WASAPI buffer before writing the local pipe.
                writer.Write(devicePos);writer.Write(qpcPos);writer.Write(n);writer.Write(flags);
                byte[] bytes=new byte[checked(frame.Length*4)];Buffer.BlockCopy(frame,0,bytes,0,bytes.Length);writer.Write(bytes);writer.Flush();
                Check(cap.GetNextPacketSize(out size));
             }
          }
          return 0;
       }finally{if(started)a.Stop();if(cap!=null)Marshal.ReleaseComObject(cap);Marshal.ReleaseComObject(a);Marshal.ReleaseComObject(d);}
    }
    static int SelfTest(){
       var f=new NativeFormat(48000,2,32,32,3,"ieee-float",8,0xfffe);
       // Numerical synthetic layout only; no device opened or playback.
       var v=new float[]{.25f,-.25f,0f,0f};var bytes=new byte[16];Buffer.BlockCopy(v,0,bytes,0,16);
       var decoded=Decode(bytes,2,f);if(!decoded.SequenceEqual(v))throw new Exception("float interleaved mismatch");
       var p=new NativeFormat(48000,1,16,16,0,"pcm",2,1);
       var x=Decode(new byte[]{0,128,0,0,255,127},3,p);if(x[0]!=-1||x[1]!=0||x[2]<.9999f)throw new Exception("PCM conversion");
       var timeline=new IdleTimeline();if(timeline.Offer(1,10000000,false)!=null)throw new Exception("active accepted");
       var a=timeline.Offer(1,10100000,true);var b=timeline.Offer(1,10200000,true);
       if(a?.Start!=10100000||b?.Start!=10100000||b?.End!=10200000)throw new Exception("idle interval");
       if(timeline.Offer(2,10300000,false)!=null||timeline.Offer(2,10400000,true)?.Start!=10400000)throw new Exception("active/idle transition");
       if(timeline.Offer(2,13000000,true)?.Start!=13000000)throw new Exception("gap accepted");
       Console.WriteLine("Synthetic float/stereo, PCM16 and idle active/idle/active controls passed; no audio endpoint opened");
       return 0;
    }

    // Anonymous stdin pipe is an owner lifetime lease, not an audio/control interface.
    // Its writer is held only by the spawning wake process. EOF releases this
    // exact capture even when WASAPI has no packets or its stdout is blocked.
    static void StartParentLease(){
        var input=Console.OpenStandardInput();
        var guard=new Thread(()=>{
            try{input.ReadByte();}catch(IOException){}
            finally{Environment.Exit(0);}
        }){IsBackground=true,Name="wake-parent-lifetime-lease"};
        guard.Start();
    }
    [MTAThread]static int Main(string[] args){
       try{
          if(args.Length==1&&args[0]=="selftest")return SelfTest();
           if(args.Length==1&&args[0]=="lease-selftest"){StartParentLease();Console.WriteLine("lease-ready");Thread.Sleep(Timeout.Infinite);return 0;}
          if(!((args.Length==3&&args[0]=="describe")||(args.Length==4&&args[0]=="capture"&&args[3]=="--parent-lease-stdin"))||args[1]!="--device-uid"){Console.Error.WriteLine("Usage: WindowsPlaybackReference describe|capture --device-uid ID");return 2;}
          if(args[0]=="capture")StartParentLease();
           var e=(IMMDeviceEnumerator)new MMDeviceEnumeratorCom();
          try{return args[0]=="describe"?Describe(e,args[2]):Capture(e,args[2]);}finally{Marshal.ReleaseComObject(e);}
       }catch(Exception x){Console.Error.WriteLine(x.GetType().Name+": "+x.Message);return 3;}
    }
}
