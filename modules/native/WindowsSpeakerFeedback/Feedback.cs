using System.Collections.Concurrent;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json;

// Dedicated low-latency, exact-physical WASAPI notification stream.
// Independent of scheduled group renderer and its music timeline.
static class FeedbackProgram {
    static readonly Guid ClientId=new("1CB9AD4C-DBFA-4c32-B178-C2F568A703B2"), RenderId=new("F294ACFC-3146-4483-A7BF-ADDCA7C260E2");
    static void Check(int result){if(result<0)Marshal.ThrowExceptionForHR(result);}
    static long Clock()=> (long)(Stopwatch.GetTimestamp()*(1_000_000_000.0/Stopwatch.Frequency));
    static readonly object OutputLock=new();
    static void Emit(object receipt){lock(OutputLock)Console.WriteLine(JsonSerializer.Serialize(receipt));}
    sealed record Cue(string Id,string Kind,long Received,float[] Pcm);
    sealed class State { public volatile bool Eof; public int Busy; }
    static float[] Wave(string kind){
        (int hz1,int ms1,int hz2,int ms2,int gap)=kind switch {
            "wake"=>(2200,48,2800,55,18),"sleep"=>(2500,50,1550,75,22),
            "thinking"=>(1850,40,1850,40,38),_=>throw new ArgumentException("invalid cue")};
        // Preserve the original 16k envelope, frequencies, lengths and effective
        // Rain stream gain (.15); native shared-mode output honors device volume.
        var s=new short[(ms1+ms2+gap)*16];
        void Note(int hz,int ms,int offset){int n=ms*16;for(int i=0;i<n;i++){double env=Math.Pow(Math.Sin(Math.PI*i/(n-1)),2);s[offset+i]=(short)Math.Floor(Math.Sin(2*Math.PI*hz*i/16000)*env*32767*.32+.5);}}
        Note(hz1,ms1,0);Note(hz2,ms2,(ms1+gap)*16);
        var data=new float[s.Length*3];
        for(int i=0;i<data.Length;i++){int j=i/3;double fraction=(i%3)/3.0;data[i]=(float)(.15*((1-fraction)*s[j]+fraction*(j+1<s.Length?s[j+1]:0))/32768.0);}
        return data;
    }
    static int Run(string uid){
        var e=(IMMDeviceEnumerator)new MMDeviceEnumeratorCom();
        Check(e.GetDevice(uid,out var d));Check(d.GetId(out string actual));if(actual!=uid)throw new InvalidOperationException("endpoint identity mismatch");
        var iid=ClientId;Check(d.Activate(ref iid,23,IntPtr.Zero,out object client));var a=(IAudioClient)client;
        var format=new WaveFormat{tag=3,channels=2,rate=48000,align=8,avgBytes=384000,bits=32,cbSize=0};
        var p=Marshal.AllocCoTaskMem(Marshal.SizeOf<WaveFormat>());
        Marshal.StructureToPtr(format,p,false);
        try{Check(a.Initialize(0,0x80000000u|0x08000000u|0x00040000u,0,0,p,IntPtr.Zero));}finally{Marshal.FreeCoTaskMem(p);}
        using var ev=new EventWaitHandle(false,EventResetMode.AutoReset);Check(a.SetEventHandle(ev.SafeWaitHandle.DangerousGetHandle()));
        iid=RenderId;Check(a.GetService(ref iid,out object ro));var render=(IAudioRenderClient)ro;
        Check(a.GetBufferSize(out uint bufferFrames));Check(a.GetStreamLatency(out long latency));
        var state=new State();var queue=new ConcurrentQueue<Cue>();
        var reader=new Thread(()=>{try{while(Console.ReadLine() is string line){
            long received=Clock();string? id=null;
            try{
                if(line.Length>300)throw new ArgumentException("invalid command");
                using var json=JsonDocument.Parse(line);var root=json.RootElement;
                id=root.GetProperty("id").GetString();string? kind=root.GetProperty("kind").GetString();
                if(!Guid.TryParseExact(id,"D",out _)||kind is not("wake" or "thinking" or "sleep"))throw new ArgumentException("invalid cue");
                var pcm=Wave(kind);
                if(Interlocked.CompareExchange(ref state.Busy,1,0)!=0){Emit(new{type="cue",id,kind,state="not-started",reason="feedback-already-playing"});continue;}
                queue.Enqueue(new Cue(id!,kind,received,pcm));
            }catch {Emit(new{type="cue",id,state="not-started",reason="invalid-command"});}
        }}finally{state.Eof=true;}}){IsBackground=true};reader.Start();
        Check(render.GetBuffer(bufferFrames,out var ptr));Check(render.ReleaseBuffer(bufferFrames,2));Check(a.Start());
        Emit(new{type="ready",uid,nativeBufferFrames=bufferFrames,streamLatencyMs=latency/10000.0,clock="QPC"});
        Cue? cue=null;int pos=0;bool marked=false;
        try{
            while(!state.Eof||cue!=null||!queue.IsEmpty){
                if(!ev.WaitOne(500))throw new TimeoutException("feedback WASAPI callback stalled");
                Check(a.GetCurrentPadding(out uint pad));uint n=bufferFrames-pad;if(n==0)continue;
                long callback=Clock();if(cue==null&&queue.TryDequeue(out var next)){cue=next;pos=0;marked=false;}
                var samples=new float[n*2];int first=-1;
                if(cue!=null)for(int i=0;i<n&&pos<cue.Pcm.Length;i++,pos++){float v=cue.Pcm[pos];samples[i*2]=samples[i*2+1]=v;if(first<0&&v!=0)first=i;}
                Check(render.GetBuffer(n,out ptr));Marshal.Copy(samples,0,ptr,samples.Length);Check(render.ReleaseBuffer(n,0));
                long submitted=Clock();
                if(cue!=null&&!marked&&first>=0){marked=true;Emit(new{type="cue",id=cue.Id,kind=cue.Kind,state="native-submitted",uid,
                    receivedQpcNs=cue.Received,submittedQpcNs=submitted,callbackQpcNs=callback,paddingFrames=pad,
                    estimatedPresentationQpcNs=callback+(long)Math.Round((pad+first)*1e9/48000),
                    receiveToSubmitMs=(submitted-cue.Received)/1e6,physicalAudibilityVerified=false});}
                if(cue!=null&&pos>=cue.Pcm.Length){cue=null;Interlocked.Exchange(ref state.Busy,0);}
            }
            return 0;
        }finally {a.Stop();Marshal.ReleaseComObject(render);Marshal.ReleaseComObject(a);Marshal.ReleaseComObject(d);Marshal.ReleaseComObject(e);}
    }
    [MTAThread]static int Main(string[] args){
        try{
            if(args.Length==2&&args[0]=="--device-uid")return Run(args[1]);
            // Hardware-free check of the existing distinct cue parameters.
            if(args.Length==1&&args[0]=="--self-test"){foreach(var k in new[]{"wake","thinking","sleep"}){var wav=Wave(k);Emit(new{kind=k,frames=wav.Length,peak=wav.Max(x=>Math.Abs(x)),first=wav[0],last=wav[^1]});}return 0;}
            return 2;
        }catch(Exception){return 3;}
    }
}
