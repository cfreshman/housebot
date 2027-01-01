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
[ComImport, Guid("F294ACFC-3146-4483-A7BF-ADDCA7C260E2"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioRenderClient {
    [PreserveSig]int GetBuffer(uint frames,out IntPtr buffer);
    [PreserveSig]int ReleaseBuffer(uint frames,uint flags);
}
[ComImport, Guid("C02216F6-8C67-4B5B-9D00-D008E73E0064"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioMeterInformation {
    [PreserveSig]int GetPeakValue(out float level);
    [PreserveSig]int GetMeteringChannelCount(out uint channels);
    [PreserveSig]int GetChannelsPeakValues(uint channels,IntPtr peaks);
    [PreserveSig]int QueryHardwareSupport(out uint flags);
}
sealed record SourcePacket(ulong HostNs,uint Frames,float[] PCM);
sealed record RefPacket(ulong HostNs,ulong StartFrame,uint Frames,uint Gap,float[] PCM);
static class Program {
    static readonly Guid AudioClientId=new("1CB9AD4C-DBFA-4c32-B178-C2F568A703B2"),RenderClientId=new("F294ACFC-3146-4483-A7BF-ADDCA7C260E2");
    static readonly PropertyKey Friendly=new(){fmtid=new Guid("A45C254E-DF1C-4EFD-8020-67D146A850E0"),pid=14};
    [DllImport("ole32.dll")]static extern int PropVariantClear(ref PropVariant v);
    static void Check(int hr){if(hr<0)Marshal.ThrowExceptionForHR(hr);}
    static long NowNs()=> (long)(Stopwatch.GetTimestamp()*(1_000_000_000.0/Stopwatch.Frequency));
    static IAudioClient Client(IMMDevice d){var iid=AudioClientId;Check(d.Activate(ref iid,23,IntPtr.Zero,out object obj));return (IAudioClient)obj;}
    static string Id(IMMDevice d){Check(d.GetId(out string id));return id;}
    static string Label(IMMDevice d){Check(d.OpenPropertyStore(0,out IPropertyStore p));var key=Friendly;Check(p.GetValue(ref key,out PropVariant v));try{return v.vt==31?Marshal.PtrToStringUni(v.ptr)??"Unknown output":"Unknown output";}finally{_=PropVariantClear(ref v);Marshal.ReleaseComObject(p);}}
    static void Discover(IMMDeviceEnumerator e){
      var roles=new Dictionary<string,string>();foreach(var role in new[]{0,1,2})if(e.GetDefaultAudioEndpoint(0,role,out var d)==0){roles[new[]{"console","multimedia","communications"}[role]]=Id(d);Marshal.ReleaseComObject(d);}
      Check(e.EnumAudioEndpoints(0,1,out var c));Check(c.GetCount(out uint count));var outputs=new List<object>();
      for(uint i=0;i<count;i++){Check(c.Item(i,out var d));var a=Client(d);Check(a.GetMixFormat(out var p));var f=Marshal.PtrToStructure<WaveFormat>(p);Marshal.FreeCoTaskMem(p);Check(a.GetDevicePeriod(out long period,out long minPeriod));var id=Id(d);
       outputs.Add(new {uid=id,name=Label(d),channels=f.channels,nominalRate=f.rate,bits=f.bits,formatTag=f.tag,defaultOutput=roles.GetValueOrDefault("multimedia")==id,defaultRoles=roles.Where(x=>x.Value==id).Select(x=>x.Key).ToArray(),defaultPeriodMs=period/10000.0,minimumPeriodMs=minPeriod/10000.0});Marshal.ReleaseComObject(a);Marshal.ReleaseComObject(d);}
      Console.WriteLine(JsonSerializer.Serialize(outputs,new JsonSerializerOptions{WriteIndented=true}));
    }
    static void Meter(IMMDeviceEnumerator e,string uid){
      Check(e.GetDevice(uid,out var d));var iid=new Guid("C02216F6-8C67-4B5B-9D00-D008E73E0064");Check(d.Activate(ref iid,23,IntPtr.Zero,out object obj));var meter=(IAudioMeterInformation)obj;
      var peaks=new List<float>();for(int i=0;i<5;i++){Check(meter.GetPeakValue(out float v));peaks.Add(v);Thread.Sleep(200);}Console.WriteLine(JsonSerializer.Serialize(new{uid,peaks,maximum=peaks.Max()}));Marshal.ReleaseComObject(meter);Marshal.ReleaseComObject(d);
    }
    static int Render(IMMDeviceEnumerator e,string uid){
      Check(e.GetDevice(uid,out var d));if(Id(d)!=uid)throw new InvalidOperationException("Physical endpoint identity mismatch");
      var a=Client(d);var f=new WaveFormat{tag=3,channels=2,rate=48000,align=8,avgBytes=384000,bits=32,cbSize=0};var p=Marshal.AllocCoTaskMem(Marshal.SizeOf<WaveFormat>());
      Marshal.StructureToPtr(f,p,false);try{Check(a.Initialize(0,0x80000000u|0x08000000u|0x00040000u,0,0,p,IntPtr.Zero));}finally{Marshal.FreeCoTaskMem(p);}
      using var ev=new EventWaitHandle(false,EventResetMode.AutoReset);Check(a.SetEventHandle(ev.SafeWaitHandle.DangerousGetHandle()));
      var iid=RenderClientId;Check(a.GetService(ref iid,out object obj));var render=(IAudioRenderClient)obj;Check(a.GetBufferSize(out uint bufferFrames));Check(a.GetStreamLatency(out long latency)); 
      var packets=new ConcurrentQueue<SourcePacket>();volatileBox done=new();Exception? readerFailure=null;using var input=Console.OpenStandardInput();
      var reader=new Thread(()=>{try{using var br=new BinaryReader(input);ulong previous=0;while(true){ulong t;try{t=br.ReadUInt64();}catch(EndOfStreamException){break;}uint n=br.ReadUInt32(),flags=br.ReadUInt32();if(n==0||n>4096||flags!=0||t<previous)throw new InvalidDataException("invalid input packet");byte[] b=br.ReadBytes((int)n*8);if(b.Length!=n*8)throw new EndOfStreamException("PCM truncated");var pcm=new float[(int)n*2];Buffer.BlockCopy(b,0,pcm,0,b.Length);if(pcm.Any(x=>!float.IsFinite(x)))throw new InvalidDataException("nonfinite PCM");previous=t+(ulong)Math.Round(n*1e9/48000);if(packets.Count>=256)throw new InvalidDataException("renderer queue overflow");packets.Enqueue(new SourcePacket(t,n,pcm));}}catch(Exception x){readerFailure=x;}finally{done.Value=true;}}){IsBackground=true};reader.Start();
      // Native physical endpoint explicitly selected. No system default, gain or mute changes.
      Check(render.GetBuffer(bufferFrames,out var bptr));Check(render.ReleaseBuffer(bufferFrames,2));Check(a.Start());
      Console.Error.WriteLine($"Housebot call renderer ready uid={uid} nativeBufferFrames={bufferFrames} streamLatencyMs={latency/10000.0:F3}");
      // Dedicated call-only postgain digital reference. The audio callback never
      // blocks on the consumer; any lost reference is explicitly reported.
      var refs=new ConcurrentQueue<RefPacket>();using var refWake=new AutoResetEvent(false);volatileBox refDone=new();bool refFailed=false;
      var refWriter=new Thread(()=>{try{using var w=new BinaryWriter(Console.OpenStandardOutput());while(!refDone.Value||!refs.IsEmpty){if(!refs.TryDequeue(out var x)){refWake.WaitOne(50);continue;}WriteReference(w,x);w.Flush();}}catch{refFailed=true;}}){IsBackground=true};refWriter.Start();
      ulong refStart=0;uint refGap=0;

      long renderedFrames=0,lateFrames=0;bool receipt=false;double nsPerFrame=1e9/48000;double? nextHost=null;int lastIndex=-1;
      try{while(!done.Value||!packets.IsEmpty){if(!ev.WaitOne(500))throw new TimeoutException("WASAPI render event stalled");Check(a.GetCurrentPadding(out uint pad));uint n=bufferFrames-pad;if(n==0)continue;long callback=NowNs();double observed=callback+pad*nsPerFrame;double baseNs=nextHost??observed;if(Math.Abs(observed-baseNs)>20e6&&packets.IsEmpty)baseNs=observed;nextHost=baseNs+n*nsPerFrame;var pcm=new float[n*2];
       for(int i=0;i<n;i++){double t=baseNs+i*nsPerFrame;while(packets.TryPeek(out var q)){double end=q.HostNs+q.Frames*nsPerFrame;if(t>=end){if(lastIndex+1<q.Frames)lateFrames+=q.Frames-(lastIndex+1);packets.TryDequeue(out _);lastIndex=-1;continue;}if(t+nsPerFrame/2<q.HostNs)break;int ix=(int)Math.Round((t-q.HostNs)/nsPerFrame);if(ix<0)ix=0;if(ix>=q.Frames){packets.TryDequeue(out _);lastIndex=-1;continue;}pcm[i*2]=q.PCM[ix*2];pcm[i*2+1]=q.PCM[ix*2+1];lastIndex=ix;renderedFrames++;if(!receipt&&(pcm[i*2]!=0||pcm[i*2+1]!=0)){receipt=true;Console.Error.WriteLine($"first-rendered hostNs={(long)t} scheduledNs={q.HostNs} callbackHostNs={callback}");}break;}}
       Check(render.GetBuffer(n,out bptr));Marshal.Copy(pcm,0,bptr,pcm.Length);Check(render.ReleaseBuffer(n,0));
       // Reference only the exact postgain call samples submitted to this
       // explicit physical WASAPI endpoint, not ambient/system/program mix.
       for(int off=0;off<(int)n;off+=512){uint count=(uint)Math.Min(512,(int)n-off);if(refFailed||refs.Count>=64){refGap=(uint)Math.Min((ulong)uint.MaxValue,(ulong)refGap+count);refStart+=count;continue;}var part=new float[count*2];Array.Copy(pcm,off*2,part,0,(int)count*2);refs.Enqueue(new RefPacket((ulong)Math.Round(baseNs+off*nsPerFrame),refStart,count,refGap,part));refStart+=count;refGap=0;refWake.Set();}

       if(readerFailure!=null)throw readerFailure;}
       return readerFailure==null?0:4;
      }finally{a.Stop();refDone.Value=true;refWake.Set();refWriter.Join(1000);Console.Error.WriteLine($"rendered={renderedFrames}, expired-block-frames={lateFrames}");Marshal.ReleaseComObject(render);Marshal.ReleaseComObject(a);Marshal.ReleaseComObject(d);}
    }
    static void WriteReference(BinaryWriter w,RefPacket x){w.Write(x.HostNs);w.Write(x.StartFrame);w.Write(x.Frames);w.Write(x.Gap);foreach(float v in x.PCM)w.Write(v);}
    static int SelfTestReference(){
      using var ms=new MemoryStream();using(var w=new BinaryWriter(ms,System.Text.Encoding.UTF8,true)){WriteReference(w,new RefPacket(123456789,512,2,8,new float[]{.25f,.25f,-.5f,-.5f}));}
      if(ms.Length!=40)throw new InvalidDataException("reference packet length");ms.Position=0;using var r=new BinaryReader(ms);
      if(r.ReadUInt64()!=123456789||r.ReadUInt64()!=512||r.ReadUInt32()!=2||r.ReadUInt32()!=8||r.ReadSingle()!=.25f||r.ReadSingle()!=.25f||r.ReadSingle()!=-.5f||r.ReadSingle()!=-.5f)throw new InvalidDataException("reference packet mismatch");
      Console.WriteLine(JsonSerializer.Serialize(new{pass=true,frames=2,bytes=40,discontinuityFrames=8,physicalOutput=false}));return 0;
    }
    sealed class volatileBox{public volatile bool Value;}
    [MTAThread]static int Main(string[] args){
      if(args.Length==1&&args[0]=="self-test-reference")return SelfTestReference();
      try{var e=(IMMDeviceEnumerator)new MMDeviceEnumeratorCom();try{if(args.Length==1&&args[0]=="discover"){Discover(e);return 0;}if(args.Length==3&&args[0]=="meter"&&args[1]=="--device-uid"){Meter(e,args[2]);return 0;}if(args.Length==3&&args[0]=="render"&&args[1]=="--device-uid")return Render(e,args[2]);Console.Error.WriteLine("Usage: WindowsSpeaker discover | render --device-uid ID");return 2;}finally{Marshal.ReleaseComObject(e);}}catch(Exception x){Console.Error.WriteLine(x.ToString());return 3;}
    }
}




