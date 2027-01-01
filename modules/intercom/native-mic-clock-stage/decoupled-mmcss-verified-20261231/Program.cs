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
sealed record NativeFormat(int Rate,int Channels,int Bits,int ValidBits,uint ChannelMask,string Subtype,int Align,int Tag);
static class Program {
    static string capturePhase="entry";
    static readonly Guid AudioClientId=new("1CB9AD4C-DBFA-4c32-B178-C2F568A703B2"),CaptureClientId=new("C8ADBD64-E71E-48a0-A4DE-185C395CD317");
    static readonly Guid FloatSubtype=new("00000003-0000-0010-8000-00AA00389B71"),PcmSubtype=new("00000001-0000-0010-8000-00AA00389B71");
    const uint EVENTCALLBACK=0x00040000, SILENT=2;
    static void Check(int hr){if(hr<0)Marshal.ThrowExceptionForHR(hr);}
    static string Id(IMMDevice d){Check(d.GetId(out string id));return id;}
    static IAudioClient Client(IMMDevice d){var iid=AudioClientId;Check(d.Activate(ref iid,23,IntPtr.Zero,out object o));return (IAudioClient)o;}
    static IMMDevice ExactCapture(IMMDeviceEnumerator e,string uid) {
       // Enumerate only active capture endpoints. Never accept render UID,
       // nor silently fall back to the system default or a different endpoint.
       Check(e.EnumAudioEndpoints(1,1,out var list));
       try{Check(list.GetCount(out uint c));for(uint i=0;i<c;i++){
          Check(list.Item(i,out var d));
          if(StringComparer.OrdinalIgnoreCase.Equals(Id(d),uid)){Check(d.GetState(out uint state));if(state==1)return d;}
          Marshal.ReleaseComObject(d);
       }}finally{Marshal.ReleaseComObject(list);}
       throw new InvalidOperationException("Exact enrolled active capture endpoint is unavailable");
    }
    [DllImport("ole32.dll")] static extern int PropVariantClear(ref PropVariant v);
    static string Friendly(IMMDevice d){
       Check(d.OpenPropertyStore(0,out var s));try{
          var key=new PropertyKey{fmtid=new Guid("A45C254E-DF1C-4EFD-8020-67D146A850E0"),pid=14};
          Check(s.GetValue(ref key,out var v));try{return v.vt==31&&v.ptr!=IntPtr.Zero?Marshal.PtrToStringUni(v.ptr)??"":"";}finally{PropVariantClear(ref v);}
       }finally{Marshal.ReleaseComObject(s);}
    }
    static int ListCapture(IMMDeviceEnumerator e){
       // Discovery only; never opens or initializes an audio client.
       Check(e.EnumAudioEndpoints(1,1,out var list));try{Check(list.GetCount(out uint n));var rows=new List<object>();
          for(uint i=0;i<n;i++){Check(list.Item(i,out var d));try{Check(d.GetState(out uint st));rows.Add(new{endpointUid=Id(d),name=Friendly(d),active=st==1});}finally{Marshal.ReleaseComObject(d);}}
          Console.WriteLine(JsonSerializer.Serialize(rows));return 0;
       }finally{Marshal.ReleaseComObject(list);}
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
    static object Header(string uid,NativeFormat f,long period,long latency,string? captureTransport=null,bool? mmcssAudioRegistered=null,int? mmcssWin32Error=null,int? captureQueueFrames=null) => new {
       type="physical-microphone-pcm",source="wasapi-capture",endpointUid=uid,format="f32le",rate=f.Rate,channels=f.Channels,
       nativeBits=f.Bits,nativeValidBits=f.ValidBits,nativeTag=f.Tag,nativeSubtype=f.Subtype,channelMask=f.ChannelMask,
       devicePeriodMs=period/10000.0,streamLatencyMs=latency/10000.0,packetHeader="u64 devicePositionFrames,u64 qpcPosition100ns,u32 frames,u32 flags",
       clockBasis="WASAPI endpoint device frames and QPC 100ns; endpoint capture timestamp; not calibrated acoustic propagation",captureTransport,mmcssAudioRegistered,mmcssWin32Error,captureQueueFrames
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
       var d=ExactCapture(e,uid);try{var a=Client(d);try{Check(a.GetMixFormat(out var p));try{var f=Parse(p);Check(a.GetDevicePeriod(out long period,out _));Console.WriteLine(JsonSerializer.Serialize(Header(Id(d),f,period,0)));return 0;}finally{Marshal.FreeCoTaskMem(p);}}finally{Marshal.ReleaseComObject(a);}}finally{Marshal.ReleaseComObject(d);}
    }

    // Acquire and release WASAPI packets independently of pipe transport. The
    // writer owns conversions/serialization; bounded backlog never blocks ADC.
    sealed record RawCapturePacket(ulong Position, ulong Qpc, uint Frames, uint Flags, byte[] Raw);
    sealed class CaptureTransport : IDisposable {
        readonly ConcurrentQueue<RawCapturePacket> queue = new();
        readonly AutoResetEvent ready = new(false);
        readonly Thread thread;
        readonly Action<RawCapturePacket> write;
        readonly long maxFrames;
        long pendingFrames, droppedFrames;
        volatile bool completed;
        volatile Exception? failure;
        public Exception? Failure => failure;
        public long DroppedFrames => Interlocked.Read(ref droppedFrames);
        public CaptureTransport(int captureRate, Action<RawCapturePacket> writePacket) {
            // The existing dictated-audio deadline is 500 ms. Queued audio
            // older than that cannot improve that path; bound *sample count*,
            // not variable WASAPI packet count. A subsequent device position
            // exposes any actual packet loss to the existing reader.
            maxFrames = captureRate / 2;
            write = writePacket;
            thread = new Thread(Run) { IsBackground=true,Name="native-mic-pipe-writer" };
            thread.Start();
        }
        public bool Offer(RawCapturePacket packet) {
            if (completed || Failure != null) return false;
            if (Interlocked.Add(ref pendingFrames, packet.Frames) > maxFrames) {
                Interlocked.Add(ref pendingFrames,-(long)packet.Frames);
                Interlocked.Add(ref droppedFrames,packet.Frames);
                return false;
            }
            queue.Enqueue(packet); ready.Set(); return true;
        }
        void Run() {
            try {
                while (true) {
                    while (queue.TryDequeue(out var packet)) {
                        write(packet);
                        Interlocked.Add(ref pendingFrames,-(long)packet.Frames);
                    }
                    if (completed) break;
                    ready.WaitOne();
                }
            } catch (Exception e) { failure=e; }
        }
        public void Dispose() {
            completed=true; ready.Set();
            if(thread.Join(1200)) ready.Dispose();
            // Parent lease and process exit terminate an irrecoverably blocked
            // writer; the acquisition thread never joins during normal capture.
        }
    }
    [DllImport("avrt.dll",CharSet=CharSet.Unicode,ExactSpelling=true,SetLastError=true)]
    static extern IntPtr AvSetMmThreadCharacteristicsW(string taskName,ref uint taskIndex);
    [DllImport("avrt.dll",ExactSpelling=true,SetLastError=true)]
    [return:MarshalAs(UnmanagedType.Bool)]
    static extern bool AvRevertMmThreadCharacteristics(IntPtr handle);
    static void WriteCapturePacket(BinaryWriter writer, RawCapturePacket packet, NativeFormat f) {
        float[] frame=(packet.Flags&SILENT)!=0 ? new float[checked((int)packet.Frames*f.Channels)] : Decode(packet.Raw,(int)packet.Frames,f);
        writer.Write(packet.Position);writer.Write(packet.Qpc);writer.Write(packet.Frames);writer.Write(packet.Flags);
        byte[] bytes=new byte[checked(frame.Length*4)];
        Buffer.BlockCopy(frame,0,bytes,0,bytes.Length);writer.Write(bytes);writer.Flush();
    }
    static int MmcssSelfTest(){
        uint index=0;IntPtr handle=AvSetMmThreadCharacteristicsW("Audio",ref index);
        int error=handle==IntPtr.Zero?Marshal.GetLastWin32Error():0;
        bool restored=handle!=IntPtr.Zero&&AvRevertMmThreadCharacteristics(handle);
        Console.WriteLine(JsonSerializer.Serialize(new{registered=handle!=IntPtr.Zero,win32Error=error,restored}));
        return handle==IntPtr.Zero||!restored?1:0;
    }
    static int TransportSelfTest() {
        // Generated position metadata only: intentionally stall output and
        // verify ADC side never waits and never fabricates data or positions.
        using var entered=new ManualResetEventSlim();using var release=new ManualResetEventSlim();
        var received=new ConcurrentQueue<ulong>();
        using(var transport=new CaptureTransport(1000,packet=>{
            if(packet.Position==0){entered.Set();release.Wait();}
            received.Enqueue(packet.Position);
        })) {
            if(!transport.Offer(new(0,0,100,0,new byte[0])))throw new Exception("first packet rejected");
            if(!entered.Wait(3000))throw new Exception("writer not started");
            try {
                for(ulong i=1;i<5;i++) if(!transport.Offer(new(i*100,0,100,0,new byte[0])))throw new Exception("bounded packet unexpectedly rejected");
                if(transport.Offer(new(500,0,100,0,new byte[0])))throw new Exception("overflow silently accepted");
                if(transport.DroppedFrames!=100)throw new Exception("incorrect loss count");
            } finally {release.Set();}
            if(!SpinWait.SpinUntil(()=>received.Count==5,3000))throw new Exception("writer did not recover");
            if(!transport.Offer(new(600,0,100,0,new byte[0])))throw new Exception("post-overflow packet dropped");
            if(!SpinWait.SpinUntil(()=>received.Count==6,3000))throw new Exception("post-overflow packet delayed");
        }
        if(!received.SequenceEqual(new ulong[]{0,100,200,300,400,600}))throw new Exception("ordering or exact gap changed");
        Console.WriteLine("PASS: stalled generated writer; 100 missing frames explicit by original positions; acquisition stayed nonblocking; recovered in order.");
        return 0;
    }

    static int Capture(IMMDeviceEnumerator e,string uid) {
       capturePhase="endpoint"; var d=ExactCapture(e,uid); capturePhase="activate"; var a=Client(d);IAudioCaptureClient? cap=null;bool started=false,done=false; IntPtr mmcss=IntPtr.Zero;
       Console.CancelKeyPress+=(s,v)=>{v.Cancel=true;done=true;};
       try{
          capturePhase="mix-format"; Check(a.GetMixFormat(out var p)); NativeFormat f;
          try{f=Parse(p);capturePhase="initialize";Check(a.Initialize(0,EVENTCALLBACK,0,0,p,IntPtr.Zero));}finally{Marshal.FreeCoTaskMem(p);}
          using var ev=new EventWaitHandle(false,EventResetMode.AutoReset);
          capturePhase="set-event"; Check(a.SetEventHandle(ev.SafeWaitHandle.DangerousGetHandle()));
          capturePhase="capture-service"; var iid=CaptureClientId;Check(a.GetService(ref iid,out object obj));cap=(IAudioCaptureClient)obj;
          capturePhase="latency"; Check(a.GetDevicePeriod(out long period,out _));Check(a.GetStreamLatency(out long latency));
          using var stdout=Console.OpenStandardOutput();using var writer=new BinaryWriter(stdout);
          uint taskIndex=0; mmcss=AvSetMmThreadCharacteristicsW("Audio",ref taskIndex);
          int win32Error=mmcss==IntPtr.Zero?Marshal.GetLastWin32Error():0;
          byte[] h=System.Text.Encoding.UTF8.GetBytes(JsonSerializer.Serialize(Header(Id(d),f,period,latency,"async-pipe",mmcss!=IntPtr.Zero,win32Error,f.Rate/2))+"\n");
          capturePhase="header"; writer.Write(h);writer.Flush();
          using var transport=new CaptureTransport(f.Rate,packet=>WriteCapturePacket(writer,packet,f));
          capturePhase="start"; Check(a.Start());started=true;capturePhase="read-packet";
          while(!done){
             // Idle endpoint can provide no capture packets: do not synthesize
             // silent PCM or report a false timestamp. Read only real packets.
             ev.WaitOne(100);if(transport.Failure!=null)throw new IOException("capture transport failed",transport.Failure);Check(cap.GetNextPacketSize(out uint size));
             while(size>0){
                Check(cap.GetBuffer(out IntPtr ptr,out uint n,out uint flags,out ulong devicePos,out ulong qpcPos));
                if(n==0)break; // no acquired packet; no fabricated silence or timestamp
                byte[] data;
                try{
                   if(n>f.Rate*2)throw new InvalidDataException("unexpected packet frames");
                   if((flags&SILENT)!=0)data=Array.Empty<byte>();
                   else{if(ptr==IntPtr.Zero)throw new InvalidDataException("missing nonsilent packet");data=new byte[checked((int)n*f.Align)];Marshal.Copy(ptr,data,0,data.Length);}
                }finally{Check(cap.ReleaseBuffer(n));}
                // No decode, write, or flush on the WASAPI acquisition loop.
                transport.Offer(new(devicePos,qpcPos,n,flags,data));
                if(transport.Failure!=null)throw new IOException("capture transport failed",transport.Failure);
                Check(cap.GetNextPacketSize(out size));
             }
          }
          return 0;
       }finally{if(started)a.Stop();if(mmcss!=IntPtr.Zero)AvRevertMmThreadCharacteristics(mmcss);if(cap!=null)Marshal.ReleaseComObject(cap);Marshal.ReleaseComObject(a);Marshal.ReleaseComObject(d);}
    }
    static int PacketSelfTest(){
       // Pure generated transport: no IMMDevice, IAudioClient or capture.
       var f=new NativeFormat(44100,1,32,32,4,"ieee-float",4,0xfffe);
       using var stdout=Console.OpenStandardOutput();using var writer=new BinaryWriter(stdout);
       writer.Write(System.Text.Encoding.UTF8.GetBytes(JsonSerializer.Serialize(Header("synthetic-mic",f,100000,0))+"\n"));
       ulong pos=0;var counts=new uint[]{441,500,2587,1764,1764,3528};
       for(int j=0;j<counts.Length;j++){
          uint n=counts[j];uint flags=j==3?4u:j==5?1u:0u;
          if(j==5)pos+=88;
          ulong qpc=flags==4?0:1000000000ul+(ulong)Math.Round(pos*10000000.0/44100);
          writer.Write(pos);writer.Write(qpc);writer.Write(n);writer.Write(flags);
          var b=new byte[checked((int)n*4)];for(int k=0;k<(int)n;k++){float v=((int)((pos+(ulong)k)%101)-50)/100f;BitConverter.GetBytes(v).CopyTo(b,k*4);}
          writer.Write(b);pos+=n;
       }
       writer.Flush();return 0;
    }
    static int SelfTest(){
       var f=new NativeFormat(48000,2,32,32,3,"ieee-float",8,0xfffe);
       // Numerical synthetic layout only; no device opened or playback.
       var v=new float[]{.25f,-.25f,0f,0f};var bytes=new byte[16];Buffer.BlockCopy(v,0,bytes,0,16);
       var decoded=Decode(bytes,2,f);if(!decoded.SequenceEqual(v))throw new Exception("float interleaved mismatch");
       var p=new NativeFormat(48000,1,16,16,0,"pcm",2,1);
       var x=Decode(new byte[]{0,128,0,0,255,127},3,p);if(x[0]!=-1||x[1]!=0||x[2]<.9999f)throw new Exception("PCM conversion");
       Console.WriteLine("Synthetic float/stereo and PCM16 conversion passed; no audio endpoint opened");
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
          if(args.Length==1&&args[0]=="fault-selftest"){capturePhase="initialize";Marshal.ThrowExceptionForHR(unchecked((int)0x8889000A));}
          if(args.Length==1&&args[0]=="selftest")return SelfTest();
          if(args.Length==1&&args[0]=="mmcss-selftest")return MmcssSelfTest();
          if(args.Length==1&&args[0]=="transport-selftest")return TransportSelfTest();
          if(args.Length==1&&args[0]=="packet-selftest")return PacketSelfTest();
           if(args.Length==1&&args[0]=="lease-selftest"){StartParentLease();Console.WriteLine("lease-ready");Thread.Sleep(Timeout.Infinite);return 0;}
          if(args.Length==1&&args[0]=="list"){var en=(IMMDeviceEnumerator)new MMDeviceEnumeratorCom();try{return ListCapture(en);}finally{Marshal.ReleaseComObject(en);}}
          if(!((args.Length==3&&args[0]=="describe")||(args.Length==5&&args[0]=="capture"&&args[3]=="--parent-lease-stdin"&&args[4]=="--approved-single-wake-capture"))||args[1]!="--device-uid"){Console.Error.WriteLine("Usage: WindowsMicrophoneCapture list|describe|capture --device-uid ID");return 2;}
          if(args[0]=="capture")StartParentLease();
           var e=(IMMDeviceEnumerator)new MMDeviceEnumeratorCom();
          try{return args[0]=="describe"?Describe(e,args[2]):Capture(e,args[2]);}finally{Marshal.ReleaseComObject(e);}
       }catch(Exception x){Console.Error.WriteLine(JsonSerializer.Serialize(new {type=x.GetType().Name,phase=capturePhase,hresult=x.HResult}));return 3;}
    }
}
