#include "registered_rtsp_source.hpp"
#include <livekit/livekit.h>
#include <chrono>
#include <iostream>
using namespace housebot::guest;
namespace housebot::guest { void publish_single_verified_source(livekit::Room&,EncodedSource&,const SourceBinding&,const std::function<bool()>&,const std::function<int64_t()>&); }
static int64_t now(){return std::chrono::duration_cast<std::chrono::microseconds>(std::chrono::steady_clock::now().time_since_epoch()).count();}
static int64_t wall(){return std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::system_clock::now().time_since_epoch()).count();}
class Logged final:public EncodedSource{
 RtspEncodedSource& src_;
 public:Logged(RtspEncodedSource& s):src_(s){}
 std::optional<AccessUnit> next(int64_t deadline)override{
  auto f=src_.next(deadline);if(f&&f->independent_keyframe)std::cerr<<"key cfg "<<f->decoder_config_ready<<" lag "<<f->live_edge_lag_us<<"\n";if(f)std::cout<<"AU "<<f->sequence<<" "<<wall()<<" "<<f->data.size()<<" "<<f->independent_keyframe<<"\n"<<std::flush;return f;
 }
 bool request_keyframe()override{return src_.request_keyframe();}
 void close()noexcept override{src_.close();}
};
int main(int argc,char**argv){
 if(argc!=2)return 2;std::string mode=argv[1];if(mode!="low"&&mode!="full")return 2;bool full=mode=="full";
 std::string url,token,key;std::getline(std::cin,url);std::getline(std::cin,token);std::getline(std::cin,key);
 if(url!="ws://127.0.0.1:17980"||token.empty()||key.size()<32)return 2;
 livekit::initialize(livekit::LogLevel::Error);
 try{
  SourceBinding b{"synthetic-source","synthetic-epoch",Codec::H264,full?1280u:320u,full?720u:180u};
  livekit::RoomOptions opts;opts.auto_subscribe=false;livekit::E2EEOptions e2ee;e2ee.key_provider_options.shared_key=std::vector<uint8_t>(key.begin(),key.end());opts.encryption=e2ee;
  livekit::Room room;if(!room.connect(url,token,opts))throw std::runtime_error("room failed");
  auto expiry=now()+8000000;auto alive=[&]{return now()<expiry;};
  RtspEncodedSource src({b,17985,"synthetic-video",true},alive,now,now()+2500000);Logged logged(src);
  publish_single_verified_source(room,logged,b,[&]{return alive()&&!src.closed();},now);
  std::cout<<"COMPLETE\n"<<std::flush;
 }catch(...){std::cerr<<"fixture error\n";livekit::shutdown();return 1;}
 livekit::shutdown();return 0;
}


