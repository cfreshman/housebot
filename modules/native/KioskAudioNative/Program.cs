using System.Buffers.Binary;
using System.Diagnostics;
using System.Net;
using System.Net.Sockets;
using System.Text.Json;
using System.Text.RegularExpressions;
static class Program {
 const int Limit=16000;
 static long QpcNs()=> (long)(Stopwatch.GetTimestamp()*(1_000_000_000.0/Stopwatch.Frequency));
 static JsonDocument? Read(Stream stream){
  var head=new byte[4];int n=stream.Read(head,0,4);if(n==0)return null;
  if(n<4)stream.ReadExactly(head.AsSpan(n));
  int len=BinaryPrimitives.ReadInt32LittleEndian(head);if(len<2||len>Limit)throw new InvalidDataException("invalid framed payload");
  byte[] body=new byte[len];stream.ReadExactly(body);return JsonDocument.Parse(body);
 }
 static void Write(Stream stream,object msg){
  var bytes=JsonSerializer.SerializeToUtf8Bytes(msg);if(bytes.Length>Limit)throw new InvalidDataException("oversize message");
  byte[] head=new byte[4];BinaryPrimitives.WriteInt32LittleEndian(head,bytes.Length);stream.Write(head);stream.Write(bytes);stream.Flush();
 }
 static bool IsId(string? id)=>Guid.TryParseExact(id,"D",out _);
 static object Frame(JsonElement m,string epoch,ref int seq,ref long lastEnd,long received){
  if(m.GetProperty("type").GetString()!="pcm"||m.GetProperty("epoch").GetString()!=epoch)throw new InvalidDataException("invalid origin message");
  int s=m.GetProperty("sequence").GetInt32(),frames=m.GetProperty("frames").GetInt32(),rate=m.GetProperty("rate").GetInt32();
  long first=m.GetProperty("firstFrame").GetInt64();
  if(s<=seq||first<lastEnd||first<0||frames<1||frames>960||rate!=48000)throw new InvalidDataException("invalid source timeline");
  var b64=m.GetProperty("pcmBase64").GetString()??"";var data=Convert.FromBase64String(b64);if(data.Length!=frames*8)throw new InvalidDataException("invalid stereo PCM");
  for(int i=0;i<data.Length;i+=4)if(!float.IsFinite(BitConverter.ToSingle(data,i)))throw new InvalidDataException("invalid sample");
  seq=s;lastEnd=first+frames;
  return new{type="pcm",epoch,sequence=s,firstFrame=first,frames,rate,pcmBase64=b64,receivedQpcNs=received,clockBasis="native receipt QPC; browser source sample clock relative"};
 }
 static int SelfTest(){
  var bytes=new byte[960*8];string epoch=Guid.NewGuid().ToString("D");int seq=-1;long last=-1;
  using var json=JsonDocument.Parse(JsonSerializer.Serialize(new{type="pcm",epoch,sequence=0,firstFrame=256,frames=960,rate=48000,pcmBase64=Convert.ToBase64String(bytes)}));
  var frame=Frame(json.RootElement,epoch,ref seq,ref last,12345);if(last!=1216||seq!=0)throw new Exception("timeline");
  try{Frame(json.RootElement,epoch,ref seq,ref last,12346);}catch(InvalidDataException){Console.WriteLine("Synthetic native host framing and replay rejection passed.");return 0;}return 1;
 }
 static int Main(string[] args){
  if(args.Length==1&&args[0]=="--self-test")return SelfTest();
  Stream output=Console.OpenStandardOutput();
  try{
   // Local per-user configuration contains only a registered exact extension
   // origin, loopback listener port, and random session authentication secret.
   using var cfg=JsonDocument.Parse(File.ReadAllText(Path.Combine(AppContext.BaseDirectory,"kiosk-native-config.json")));
   var extension=cfg.RootElement.GetProperty("extensionOrigin").GetString();var token=cfg.RootElement.GetProperty("token").GetString();
   int port=cfg.RootElement.GetProperty("port").GetInt32();
   if(extension==null||!Regex.IsMatch(extension,@"^chrome-extension://[a-p]{32}/$")||args.Length<1||args[0]!=extension||
      token==null||!Regex.IsMatch(token,@"^[a-f0-9]{64}$")||port<1024||port>65535)throw new InvalidDataException("unenrolled kiosk extension");
   Stream input=Console.OpenStandardInput();using var open=Read(input);
   if(open==null||open.RootElement.GetProperty("type").GetString()!="open")throw new InvalidDataException("expected open");
   string epoch=open.RootElement.GetProperty("epoch").GetString()??"";if(!IsId(epoch))throw new InvalidDataException("invalid origin session");
   using var client=new TcpClient(AddressFamily.InterNetwork){NoDelay=true,ReceiveTimeout=2000,SendTimeout=2000};
   client.Connect(IPAddress.Loopback,port);using var bridge=client.GetStream();
   Write(bridge,new{type="auth",token,epoch});
   using var ready=Read(bridge);if(ready?.RootElement.GetProperty("type").GetString()!="ready")throw new IOException("group source bridge unavailable");
   Write(output,new{type="ready"});int seq=-1;long lastEnd=-1;
   while(true){using var doc=Read(input);if(doc==null)return 0;long received=QpcNs();
    var frame=Frame(doc.RootElement,epoch,ref seq,ref lastEnd,received);Write(bridge,frame);
    using var ack=Read(bridge);if(ack?.RootElement.GetProperty("type").GetString()!="ack"||ack.RootElement.GetProperty("sequence").GetInt32()!=seq)throw new IOException("group source not accepting audio");
    var a=ack.RootElement;
    if(!a.GetProperty("accepted").GetBoolean())throw new IOException("source packet not accepted");
    Write(output,new{type="ack",sequence=seq,accepted=true,receivedToBridgeMs=a.GetProperty("receivedToBridgeMs").GetDouble(),
        sourceScheduleLagMs=a.GetProperty("sourceScheduleLagMs").GetDouble(),sourceGapFrames=a.GetProperty("sourceGapFrames").GetInt64()});
   }
  }catch(Exception){try{Write(output,new{type="error",reason="local kiosk audio path unavailable"});}catch{}return 2;}
 }
}
