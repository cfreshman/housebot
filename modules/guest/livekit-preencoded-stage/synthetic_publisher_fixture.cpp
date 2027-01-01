// Isolated generated-video fixture only. No camera, arbitrary network source,
// real authorization token, or microphone. Credentials are ephemeral loopback test values via stdin.
#include "encoded_source.hpp"
#include "annexb.hpp"
#include <livekit/livekit.h>
extern "C" {
#include <libavformat/avformat.h>
#include <libavcodec/bsf.h>
#include <libavutil/avutil.h>
}
#include <chrono>
#include <thread>
#include <iostream>
#include <filesystem>
#include <string>
#include <algorithm>
#include <cstdlib>
using namespace housebot::guest;
namespace housebot::guest { void publish_single_verified_source(livekit::Room&,EncodedSource&,const SourceBinding&,const std::function<bool()>&,const std::function<std::int64_t()>&); }
static std::int64_t mono_us(){return std::chrono::duration_cast<std::chrono::microseconds>(std::chrono::steady_clock::now().time_since_epoch()).count();}
static std::int64_t wall_ms(){return std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::system_clock::now().time_since_epoch()).count();}
static bool sps_pps(const std::vector<std::uint8_t>& b){
 bool s=false,p=false;for(std::size_t i=0;i+4<b.size();i++){std::size_t j=0;if(b[i]==0&&b[i+1]==0&&b[i+2]==1)j=i+3;else if(b[i]==0&&b[i+1]==0&&b[i+2]==0&&b[i+3]==1)j=i+4;if(j&&j<b.size()){auto n=b[j]&31;s|=n==7;p|=n==8;}}return s&&p;
}
class FixtureSource final:public EncodedSource {
 AVFormatContext* fmt_=nullptr;AVBSFContext* bsf_=nullptr;AVPacket* pkt_=nullptr;AVPacket* out_=nullptr;int stream_=-1;
 SourceBinding bind_; bool done_=false;std::uint64_t sequence_=0;
 std::optional<AccessUnit> pending_;std::optional<std::int64_t> first_pts_,anchor_;
public:
 FixtureSource(const std::string& filename,Codec codec){
  if(filename!="synthetic-h264.mp4"&&filename!="synthetic-vp8.webm")throw std::runtime_error("fixture path refused");
  if(avformat_open_input(&fmt_,filename.c_str(),nullptr,nullptr)<0||avformat_find_stream_info(fmt_,nullptr)<0)throw std::runtime_error("fixture demux open failed");
  stream_=av_find_best_stream(fmt_,AVMEDIA_TYPE_VIDEO,-1,-1,nullptr,0);
  if(stream_<0)throw std::runtime_error("fixture video not found");
  if(av_find_best_stream(fmt_,AVMEDIA_TYPE_AUDIO,-1,-1,nullptr,0)>=0)throw std::runtime_error("fixture audio forbidden");
  auto* par=fmt_->streams[stream_]->codecpar;
  if((codec==Codec::H264&&par->codec_id!=AV_CODEC_ID_H264)||(codec==Codec::VP8&&par->codec_id!=AV_CODEC_ID_VP8))throw std::runtime_error("fixture codec mismatch");
  bind_={"synthetic-source","synthetic-capture",codec,static_cast<unsigned>(par->width),static_cast<unsigned>(par->height)};
  if(codec==Codec::H264){const auto* filter=av_bsf_get_by_name("h264_mp4toannexb");if(!filter||av_bsf_alloc(filter,&bsf_)<0||avcodec_parameters_copy(bsf_->par_in,par)<0)throw std::runtime_error("Annex B setup failed");bsf_->time_base_in=fmt_->streams[stream_]->time_base;if(av_bsf_init(bsf_)<0)throw std::runtime_error("Annex B init failed");}
  pkt_=av_packet_alloc();out_=av_packet_alloc();if(!pkt_||!out_)throw std::runtime_error("packet allocation failed");
 }
 ~FixtureSource(){close();}
 SourceBinding binding()const{return bind_;}bool done()const{return done_;}
 std::optional<AccessUnit> next(std::int64_t deadline)override{
  if(done_)return std::nullopt;
  if(!pending_){
   while(av_read_frame(fmt_,pkt_)>=0){
    if(pkt_->stream_index!=stream_){av_packet_unref(pkt_);continue;}
    AVPacket* p=pkt_; AVRational tb=fmt_->streams[stream_]->time_base;
    if(bsf_){if(av_bsf_send_packet(bsf_,pkt_)<0)throw std::runtime_error("Annex B send failed");if(av_bsf_receive_packet(bsf_,out_)<0)continue;p=out_;tb=bsf_->time_base_out;}
    if(p->pts==AV_NOPTS_VALUE)throw std::runtime_error("fixture no PTS");
    auto pts=av_rescale_q(p->pts,tb,AVRational{1,1000000});
    std::vector<std::uint8_t> data(p->data,p->data+p->size);bool key=(p->flags&AV_PKT_FLAG_KEY)!=0;if(bind_.codec==Codec::H264)data=normalize_annexb(data);
    bool cfg=bind_.codec!=Codec::H264||sps_pps(data);
    pending_=AccessUnit{bind_,sequence_++,pts,0,0,key,cfg,false,std::move(data)};
    av_packet_unref(p);break;
   }
   if(!pending_){done_=true;return std::nullopt;}
  }
  if(!first_pts_){first_pts_=pending_->source_pts_us;anchor_=mono_us();}
  auto due=*anchor_+pending_->source_pts_us-*first_pts_;
  auto now=mono_us();if(due>now)std::this_thread::sleep_for(std::chrono::microseconds(std::max<std::int64_t>(0,std::min(due,deadline)-now)));
  if(mono_us()<due)return std::nullopt;
  auto f=std::move(*pending_);pending_.reset();f.observed_mono_us=mono_us();
  // Synthetic paced source: its deterministic generated live edge is current scheduled PTS.
  f.live_edge_lag_us=std::max<std::int64_t>(0,f.observed_mono_us-due);
  std::cout<<"FRAME "<<f.sequence<<" "<<wall_ms()<<" "<<f.data.size()<<" "<<f.independent_keyframe<<"\n"<<std::flush;
  return f;
 }
 bool request_keyframe()override{return false;} // prerecorded fixture cannot invent an IDR
 void close()noexcept override{done_=true;if(pkt_)av_packet_free(&pkt_);if(out_)av_packet_free(&out_);if(bsf_)av_bsf_free(&bsf_);if(fmt_)avformat_close_input(&fmt_);}
};
int main(int argc,char**argv){
 if(argc!=2)return 2;
 const std::string c=argv[1];if(c!="h264"&&c!="vp8")return 2;
 std::string url,token,key;std::getline(std::cin,url);std::getline(std::cin,token);std::getline(std::cin,key);
 // Only generated local fixture credentials; refuse external SFU endpoint.
 if(url!="ws://127.0.0.1:17980"||token.empty()||key.size()<32)return 2;
 livekit::initialize(livekit::LogLevel::Error);
 try {
  FixtureSource src(c=="h264"?"synthetic-h264.mp4":"synthetic-vp8.webm",c=="h264"?Codec::H264:Codec::VP8);
  livekit::RoomOptions opts;opts.auto_subscribe=false;
  livekit::E2EEOptions e2ee;e2ee.key_provider_options.shared_key=std::vector<std::uint8_t>(key.begin(),key.end());opts.encryption=e2ee;
  livekit::Room room;if(!room.connect(url,token,opts))throw std::runtime_error("loopback room failed");
  const auto expires=mono_us()+14000000;
  publish_single_verified_source(room,src,src.binding(),[&]{return !src.done()&&mono_us()<expires;},mono_us);
  std::cout<<"COMPLETE\n"<<std::flush;
 }catch(const std::exception&){std::cerr<<"fixture error\n";livekit::shutdown();return 1;}
 livekit::shutdown();return 0;
}

