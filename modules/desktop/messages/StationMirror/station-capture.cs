using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
using System.IO;
using System.Text;
using System.Diagnostics;
using System.Threading;
public static class StationCapture {
[StructLayout(LayoutKind.Sequential)] struct RECT{public int L,T,R,B;}
[DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr w,out RECT r);
[DllImport("user32.dll")] static extern bool PrintWindow(IntPtr hwnd,IntPtr hdc,uint flags);
[DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);
[DllImport("user32.dll")] static extern bool IsIconic(IntPtr hwnd);
[DllImport("user32.dll")] static extern bool SetProcessDPIAware();
[DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h,StringBuilder s,int n);
[DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h,out uint pid);
static bool Valid(IntPtr hwnd,int pid){uint p;GetWindowThreadProcessId(hwnd,out p);var title=new StringBuilder(300);GetWindowText(hwnd,title,300);return p==(uint)pid&&IsWindowVisible(hwnd)&&!IsIconic(hwnd)&&title.ToString()=="Station | Turtle Hares";}
public static void Run(IntPtr h,int pid,int count){
 SetProcessDPIAware();var jpeg=Array.Find(ImageCodecInfo.GetImageEncoders(),x=>x.MimeType=="image/jpeg");
 var stdout=Console.OpenStandardOutput();var sw=Stopwatch.StartNew();
 for(int i=0;count<0||i<count;i++){
  long start=sw.ElapsedMilliseconds;
  if(!Valid(h,pid))return;
  RECT r;if(!GetWindowRect(h,out r)||r.R-r.L<=0||r.B-r.T<=0)return;
  using(var b=new Bitmap(r.R-r.L,r.B-r.T,PixelFormat.Format24bppRgb)){
   using(var g=Graphics.FromImage(b)){var dc=g.GetHdc();bool ok;try{ok=PrintWindow(h,dc,2);}finally{g.ReleaseHdc(dc);}if(!ok)return;}
   long at=DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();if(!Valid(h,pid))return;
   byte[] bytes=null;
   foreach(long q in new long[]{74,60,48})using(var m=new MemoryStream())using(var e=new EncoderParameters(1)){
     e.Param[0]=new EncoderParameter(System.Drawing.Imaging.Encoder.Quality,q);b.Save(m,jpeg,e);if(m.Length<=650000){bytes=m.ToArray();break;}
   }
   if(bytes==null)return;
   // No file, screen copy or audio. Only this verified window's frame.
   var n=BitConverter.GetBytes(bytes.Length);var stamp=BitConverter.GetBytes(at);
   if(BitConverter.IsLittleEndian){Array.Reverse(n);Array.Reverse(stamp);}
   try{stdout.Write(n,0,n.Length);stdout.Write(stamp,0,stamp.Length);stdout.Write(bytes,0,bytes.Length);stdout.Flush();}catch(IOException){return;}
  }
  long delay=100-(sw.ElapsedMilliseconds-start);if(delay>0)Thread.Sleep((int)delay);
 }
}}
