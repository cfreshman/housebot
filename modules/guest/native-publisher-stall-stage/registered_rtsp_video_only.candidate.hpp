#pragma once
#include "encoded_source.hpp"
#include "annexb.hpp"
extern "C" {
#include <libavformat/avformat.h>
#include <libavcodec/bsf.h>
#include <libavutil/avutil.h>
}
#include <limits>

#include <regex>
namespace housebot::guest {
// Owner-local trusted registry route. Only video-only sources, no guest URI input.
// Caller must bind source epoch/dimensions from the actual current registered producer.
enum class RtspStopReason : int { None=0, Authorization=1, ReadDeadline=2, InputError=3, BitstreamFilter=4, InvalidPacket=5, NonMonotonicPts=6, ChangedConfig=7, MissingPts=11, InvalidPacketSize=12, CorruptPacket=13 };
struct RegisteredRtsp {SourceBinding binding;unsigned port;std::string path;bool video_only;};
class RtspEncodedSource final: public EncodedSource {
 RegisteredRtsp route_;std::function<bool()> authorized_;std::function<int64_t()> clock_;
 AVFormatContext* fmt_=nullptr;AVBSFContext* bsf_=nullptr;AVPacket *pkt_=nullptr,*out_=nullptr;
 int video_=-1;bool closed_=false;int64_t deadline_=0;uint64_t sequence_=0;
 std::optional<int64_t> previous_pts_,minimum_offset_;
 RtspStopReason stop_reason_=RtspStopReason::None;
 void fail(RtspStopReason reason) noexcept {if(stop_reason_==RtspStopReason::None)stop_reason_=reason;close();}
 // Source-native PTS relative arrival offset is not absolute exposure time.
 // The minimum observed offset estimates the lowest observed transport queue;
 // independent fresh registry edge evidence is required to prove startup freshness.
 static int interrupt(void* opaque) noexcept {
  auto* s=static_cast<RtspEncodedSource*>(opaque);
  try{return s->closed_||!s->authorized_()||s->clock_()>=s->deadline_;}catch(...){return 1;}
 }
 // Exact parameter sets from registered RTSP SDP or first full in-band config.
 // MediaMTX can deliver SPS/PPS out-of-band only; attach these same bytes on IDR.
 std::vector<std::vector<uint8_t>> sps_,pps_;
 static void parameter_sets(const std::vector<uint8_t>& b,std::vector<std::vector<uint8_t>>& s,std::vector<std::vector<uint8_t>>& p,bool& idr){
  idr=false;s.clear();p.clear();std::vector<size_t> marks;
  for(size_t i=0;i+4<b.size();i++)if(b[i]==0&&b[i+1]==0&&b[i+2]==0&&b[i+3]==1){marks.push_back(i);i+=3;}
  for(size_t i=0;i<marks.size();i++){const auto a=marks[i],z=i+1<marks.size()?marks[i+1]:b.size();const auto typ=b[a+4]&31;idr|=typ==5;
   if(typ==7)s.emplace_back(b.begin()+a,b.begin()+z);if(typ==8)p.emplace_back(b.begin()+a,b.begin()+z);}
  std::sort(s.begin(),s.end());std::sort(p.begin(),p.end());
 }
 bool bind_config(std::vector<uint8_t>& bytes,bool& idr,bool& cfg){
  std::vector<std::vector<uint8_t>> s,p;parameter_sets(bytes,s,p,idr);
  if(!s.empty()&&!sps_.empty()&&s!=sps_)return false;
  if(!p.empty()&&!pps_.empty()&&p!=pps_)return false;
  if(sps_.empty()&&!s.empty())sps_=s;
  if(pps_.empty()&&!p.empty())pps_=p;
  cfg=!sps_.empty()&&!pps_.empty();
  if(idr&&cfg&&(s.empty()||p.empty())){std::vector<uint8_t> prefix;
   for(const auto& n:sps_)prefix.insert(prefix.end(),n.begin(),n.end());
   for(const auto& n:pps_)prefix.insert(prefix.end(),n.begin(),n.end());
   prefix.insert(prefix.end(),bytes.begin(),bytes.end());bytes.swap(prefix);}
  return true;
 }
 static AVCodecID avcodec(Codec c){if(c==Codec::H264)return AV_CODEC_ID_H264;if(c==Codec::VP8)return AV_CODEC_ID_VP8;throw std::invalid_argument("codec not verified");}
public:
 RtspEncodedSource(RegisteredRtsp route,std::function<bool()> auth,std::function<int64_t()> now,int64_t setup_deadline)
  :route_(std::move(route)),authorized_(std::move(auth)),clock_(std::move(now)),deadline_(setup_deadline){
  try{
   if(!authorized_||!clock_||!authorized_()||!route_.video_only||route_.port<1024||route_.port>65535||
      !std::regex_match(route_.path,std::regex("[a-z0-9][a-z0-9-]{0,79}"))||route_.binding.source_id.empty()||route_.binding.source_epoch.empty()||
      route_.binding.width==0||route_.binding.height==0||route_.binding.width>4096||route_.binding.height>4096)throw std::runtime_error("invalid route");
   fmt_=avformat_alloc_context();if(!fmt_)throw std::runtime_error("alloc");
   fmt_->interrupt_callback={interrupt,this};
   AVDictionary* options=nullptr;
   av_dict_set(&options,"rtsp_transport","tcp",0);
   av_dict_set(&options,"allowed_media_types","video",0);
   av_dict_set(&options,"fflags","nobuffer",0);
   av_dict_set(&options,"protocol_whitelist","tcp,rtsp",0);
   // Explicit loopback route only.
   auto url=std::string("rtsp://127.0.0.1:")+std::to_string(route_.port)+"/"+route_.path;
   int rc=avformat_open_input(&fmt_,url.c_str(),av_find_input_format("rtsp"),&options);
   const bool selection_unapplied=av_dict_get(options,"allowed_media_types",nullptr,0)!=nullptr; av_dict_free(&options);if(rc<0||selection_unapplied)throw std::runtime_error("Video-only RTSP negotiation failed");
   // No decode-based stream probing. Stream metadata comes from RTSP SDP.
   for(unsigned i=0;i<fmt_->nb_streams;i++){
    auto* par=fmt_->streams[i]->codecpar;
    if(par->codec_type!=AVMEDIA_TYPE_VIDEO||video_!=-1)throw std::runtime_error("not strictly single video track");
    video_=static_cast<int>(i);
   }
   if(video_<0)throw std::runtime_error("no video");
   auto* par=fmt_->streams[video_]->codecpar;
   if(par->codec_id!=avcodec(route_.binding.codec))throw std::runtime_error("codec changed");
   // SDP dimensions may be absent; reject contradictory metadata. Upstream registry must
   // bind measured dimensions; in-band resolution/parameter-set change requires new epoch.
   if((par->width>0&&static_cast<unsigned>(par->width)!=route_.binding.width)||(par->height>0&&static_cast<unsigned>(par->height)!=route_.binding.height))throw std::runtime_error("dimensions changed");
   if(route_.binding.codec==Codec::H264){
    if(par->extradata_size>0&&par->extradata){auto config=normalize_annexb(std::vector<uint8_t>(par->extradata,par->extradata+par->extradata_size));bool idr=false;parameter_sets(config,sps_,pps_,idr);}
    auto* filter=av_bsf_get_by_name("h264_mp4toannexb");
    if(!filter||av_bsf_alloc(filter,&bsf_)<0||avcodec_parameters_copy(bsf_->par_in,par)<0)throw std::runtime_error("AnnexB setup");
    bsf_->time_base_in=fmt_->streams[video_]->time_base;
    if(av_bsf_init(bsf_)<0)throw std::runtime_error("AnnexB init");
   }
   pkt_=av_packet_alloc();out_=av_packet_alloc();if(!pkt_||!out_)throw std::runtime_error("packet allocation");
  }catch(...){close();throw;}
 }
 ~RtspEncodedSource(){close();}
 bool closed()const noexcept{return closed_;}
 RtspStopReason stop_reason()const noexcept{return stop_reason_;}
 std::optional<AccessUnit> next(int64_t deadline) override {
  if(closed_)return std::nullopt; if(!authorized_()){fail(RtspStopReason::Authorization);return std::nullopt;}
  if(clock_()>=deadline)return std::nullopt;
  deadline_=deadline;
  while(!interrupt(this)){
   av_packet_unref(pkt_);av_packet_unref(out_);
   int rc=av_read_frame(fmt_,pkt_);
   if(rc==AVERROR(EAGAIN))return std::nullopt;
   if(rc<0){fail(!authorized_()?RtspStopReason::Authorization:clock_()>=deadline_?RtspStopReason::ReadDeadline:RtspStopReason::InputError);return std::nullopt;} // An interrupted demuxer is terminal; open a new admitted source rather than assuming it can resume.
   if(pkt_->stream_index!=video_){fail(RtspStopReason::InvalidPacket);return std::nullopt;}
   AVPacket* p=pkt_;auto tb=fmt_->streams[video_]->time_base;
   if(bsf_){if(av_bsf_send_packet(bsf_,pkt_)<0){fail(RtspStopReason::BitstreamFilter);return std::nullopt;}rc=av_bsf_receive_packet(bsf_,out_);if(rc==AVERROR(EAGAIN))continue;if(rc<0){fail(RtspStopReason::BitstreamFilter);return std::nullopt;}p=out_;tb=bsf_->time_base_out;}
   if(p->pts==AV_NOPTS_VALUE&&!previous_pts_)continue;
   if(p->pts==AV_NOPTS_VALUE){fail(RtspStopReason::MissingPts);return std::nullopt;}
   if(p->size<=0||p->size>2*1024*1024){fail(RtspStopReason::InvalidPacketSize);return std::nullopt;}
   if(p->flags&AV_PKT_FLAG_CORRUPT){fail(RtspStopReason::CorruptPacket);return std::nullopt;}
   auto pts=av_rescale_q(p->pts,tb,AVRational{1,1000000});
   // Allow no silently reordered or fabricated PTS. B-frame source unsupported until
   // explicit decode-order/presentation-order transport is implemented.
   if(previous_pts_&&pts<=*previous_pts_){fail(RtspStopReason::NonMonotonicPts);return std::nullopt;}
   auto received=clock_();if(!authorized_()){fail(RtspStopReason::Authorization);return std::nullopt;}
   auto offset=received-pts;
   if(!minimum_offset_||offset<*minimum_offset_)minimum_offset_=offset;
   auto lag=offset-*minimum_offset_;
   std::vector<uint8_t> bytes(p->data,p->data+p->size);
   bool key=(p->flags&AV_PKT_FLAG_KEY)!=0,cfg=true;
   if(route_.binding.codec==Codec::H264){bytes=normalize_annexb(bytes);bool idr=false;if(!bind_config(bytes,idr,cfg)){fail(RtspStopReason::ChangedConfig);return std::nullopt;}key=idr;}
   previous_pts_=pts;
   return AccessUnit{route_.binding,sequence_++,pts,received,lag,key,cfg,false,std::move(bytes)};
  }
  return std::nullopt;
 }
 bool request_keyframe() override{return false;} // no verified upstream PLI API yet
 void close() noexcept override {
  closed_=true;if(pkt_)av_packet_free(&pkt_);if(out_)av_packet_free(&out_);if(bsf_)av_bsf_free(&bsf_);if(fmt_)avformat_close_input(&fmt_);
 }
};
}



