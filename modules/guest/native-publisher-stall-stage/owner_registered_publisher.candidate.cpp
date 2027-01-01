// Owner-local native sender candidate. Private stdin only, never arbitrary Guest URL.
#include "registered_rtsp_video_only.candidate.hpp"
#include "publisher_lease.hpp"
#include <livekit/livekit.h>
#include <chrono>
#include <iostream>
#include <thread>
#include <memory>
#include <charconv>
#include <cstdlib>
using namespace housebot::guest;
namespace housebot::guest {int publish_single_verified_source(livekit::Room&,EncodedSource&,const SourceBinding&,const std::function<bool()>&,const std::function<int64_t()>&,const std::function<void(uint64_t,size_t,bool)>&);}
static int64_t now_us(){return std::chrono::duration_cast<std::chrono::microseconds>(std::chrono::steady_clock::now().time_since_epoch()).count();}
static std::string line(size_t max){std::string v;if(!std::getline(std::cin,v)||v.empty()||v.size()>max)throw std::runtime_error("invalid init");return v;}
static unsigned num(const std::string& s,unsigned max){unsigned v=0;auto r=std::from_chars(s.data(),s.data()+s.size(),v);if(r.ec!=std::errc{}||r.ptr!=s.data()+s.size()||v<1||v>max)throw std::runtime_error("invalid numeric field");return v;}
int main(){bool initialized=false;try{
 const auto url=line(200),token=line(12000),key=line(128),source=line(80),sourceEpoch=line(200),codec=line(8);const auto width=num(line(8),4096),height=num(line(8),4096),port=num(line(8),65535);const auto path=line(80),publisherEpoch=line(100);const auto* expected=std::getenv("HOUSEBOT_OWNED_LIVEKIT_ORIGIN");if(!expected||url!=expected||url.rfind("wss://",0)!=0||url.find('@')!=std::string::npos||url.find('?')!=std::string::npos||url.find('#')!=std::string::npos||key.size()<32||port<1024)throw std::runtime_error("invalid deployment binding");
 if(codec!="h264"&&codec!="vp8")throw std::runtime_error("codec refused");const SourceBinding binding{source,sourceEpoch,codec=="h264"?Codec::H264:Codec::VP8,width,height};
 auto lease=std::make_shared<PublisherLease>(publisherEpoch);if(!lease->renew(publisherEpoch,num(line(10),1000000000),now_us()))throw std::runtime_error("invalid initial lease");
 std::thread([lease,publisherEpoch]{std::string row;while(std::getline(std::cin,row)){if(row=="stop"){lease->stop();return;}if(row.size()>140||row.rfind("lease ",0)!=0){lease->stop();return;}auto i=row.find(' ',6);if(i==std::string::npos||row.substr(6,i-6)!=publisherEpoch){lease->stop();return;}try{if(!lease->renew(publisherEpoch,num(row.substr(i+1),1000000000),now_us())){lease->stop();return;}}catch(...){lease->stop();return;}}lease->stop();}).detach();
 auto active=[lease]{return lease->active(now_us());};livekit::initialize(livekit::LogLevel::Error);initialized=true;{
 livekit::RoomOptions options;options.auto_subscribe=false;livekit::E2EEOptions e2ee;e2ee.key_provider_options.shared_key=std::vector<uint8_t>(key.begin(),key.end());options.encryption=e2ee;livekit::Room room;if(!room.connect(url,token,options)||!active())throw std::runtime_error("room unavailable");
 RtspEncodedSource input({binding,port,path,true},active,now_us,now_us()+2500000);std::cout<<"SOURCE_OPEN\n"<<std::flush;
 uint64_t count=0,bytes=0,lastSeq=0;auto receipt=[&](uint64_t seq,size_t n,bool keyframe){count++;bytes+=n;lastSeq=seq;if(count==1||count%30==0)std::cout<<"PUBLISHED "<<count<<" "<<bytes<<" "<<lastSeq<<" "<<keyframe<<"\n"<<std::flush;};
 auto reason=publish_single_verified_source(room,input,binding,[&]{return active()&&!input.closed();},now_us,receipt);const auto source_reason=static_cast<int>(input.stop_reason()); if(source_reason!=0)reason=source_reason;else if(!active())reason=1;lease->stop();std::cout<<"STOP_REASON "<<reason<<"\nSTOPPED\n"<<std::flush;}
 livekit::shutdown();return 0;
 }catch(...){if(initialized)livekit::shutdown();std::cerr<<"PUBLISHER_UNAVAILABLE\n";return 1;}}
