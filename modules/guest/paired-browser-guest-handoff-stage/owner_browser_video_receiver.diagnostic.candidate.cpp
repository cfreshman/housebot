// Core owner subscriber only: private stdin, exact approved WSS, one encrypted
// camera publication from the expected paired source identity. Decoded pixel
// buffers are never exported, written, displayed or sent anywhere by this probe.
#include <livekit/livekit.h>
#include <atomic>
#include <array>
#include <algorithm>
#include <cctype>
#include <chrono>
#include <cstdlib>
#include <iostream>
#include <mutex>
#include <thread>
#include <vector>
using namespace livekit;
using namespace std::chrono_literals;
// Numeric-only, finite generated fixture diagnostics. Never emit SDK log strings,
// URLs, tokens, keys, participant IDs or media into the receipt.
static void installDiagnosticLog(){
 static std::array<std::atomic<unsigned>,8> counts{};
 setLogCallback([](LogLevel,const std::string& logger,const std::string& message){
  std::string x=logger+" "+message;std::transform(x.begin(),x.end(),x.begin(),[](unsigned char c){return static_cast<char>(std::tolower(c));});
  const char* names[]={"ice","candidate","dtls","tls","signal","sdp","transport","other"};unsigned kind=7;
  for(unsigned i=0;i<7;++i)if(x.find(names[i])!=std::string::npos){kind=i;break;}
  const auto n=++counts[kind];if(n==1||n==10||n==100)std::cerr<<"RECEIVER_LOG_CATEGORY "<<kind<<" "<<n<<"\n"<<std::flush;
 });
}
static std::string line(size_t max){std::string s;if(!std::getline(std::cin,s)||s.empty()||s.size()>max)throw std::runtime_error("invalid init");return s;}
struct State : RoomDelegate {
 const std::string expected;
 std::atomic<bool> stop{false};
 std::mutex mutex;
 std::vector<std::shared_ptr<RemoteTrackPublication>> pending;
 std::shared_ptr<Track> track;
 std::shared_ptr<RemoteTrackPublication> pub;
 std::string selected;
 explicit State(std::string id):expected(std::move(id)){}
 bool allowed(RemoteParticipant* who,const std::shared_ptr<RemoteTrackPublication>& p) const {
  return who&&who->identity()==expected&&p&&p->kind()==TrackKind::KIND_VIDEO&&p->source()==TrackSource::SOURCE_CAMERA&&p->encryptionType()==EncryptionType::GCM;
 }
 void offer(RemoteParticipant* who,const std::shared_ptr<RemoteTrackPublication>& p){
  if(!allowed(who,p))return;std::lock_guard<std::mutex> l(mutex);
  if(selected.empty()){selected=p->sid();pending.push_back(p);}
 }
 void onTrackPublished(Room&,const TrackPublishedEvent& e) override {offer(e.participant,e.publication);}
 void onParticipantConnected(Room&,const ParticipantConnectedEvent& e) override {if(e.participant)for(const auto& v:e.participant->trackPublications())offer(e.participant,v.second);}
 void onTrackSubscribed(Room&,const TrackSubscribedEvent& e) override {
  if(!allowed(e.participant,e.publication)||!e.track)return;
  std::lock_guard<std::mutex> l(mutex);if(selected==e.publication->sid()&&!track){track=e.track;pub=e.publication;}
 }
 void onTrackUnsubscribed(Room&,const TrackUnsubscribedEvent& e) override {
  std::lock_guard<std::mutex> l(mutex);if(e.publication&&e.publication->sid()==selected)stop=true;
 }
 void onConnectionStateChanged(Room&,const ConnectionStateChangedEvent& e) override {std::cerr<<"RECEIVER_STATE "<<static_cast<int>(e.state)<<"\n"<<std::flush;}
 void onDisconnected(Room&,const DisconnectedEvent& e) override {std::cerr<<"RECEIVER_DISCONNECT "<<static_cast<int>(e.reason)<<"\n"<<std::flush;stop=true;}
};
int main(){bool initialized=false;
 try{
  const auto url=line(200),token=line(12000),key=line(128),expected=line(160),sourceId=line(80),sourceEpoch=line(200),epoch=line(100);
  const auto* origin=std::getenv("HOUSEBOT_OWNED_LIVEKIT_ORIGIN");if(!origin||url!=origin||url.rfind("wss://",0)!=0||url.find('@')!=std::string::npos||url.find('?')!=std::string::npos||url.find('#')!=std::string::npos||key.size()<32)throw std::runtime_error("invalid binding");
  auto state=std::make_shared<State>(expected);
  std::thread([state]{std::string x;while(std::getline(std::cin,x)){if(x=="stop"){state->stop=true;return;}state->stop=true;return;}state->stop=true;}).detach();
  initialize(LogLevel::Error);initialized=true;installDiagnosticLog();
  {
   RoomOptions o;o.auto_subscribe=false;o.connect_timeout=5000ms;o.join_retries=0;E2EEOptions e2ee;e2ee.key_provider_options.shared_key=std::vector<uint8_t>(key.begin(),key.end());o.encryption=e2ee;
   Room room;room.setDelegate(state.get());if(!room.connect(url,token,o)||state->stop)throw std::runtime_error("receiver unavailable");
   auto manager=room.e2eeManager().lock();if(!manager||!manager->enabled())throw std::runtime_error("encrypted receiver unavailable");
   std::cout<<"RECEIVER_READY\n"<<std::flush;
   // Connect emits publication events; also consider an existing publication snapshot.
   for(auto& weak:room.remoteParticipants())if(auto p=weak.lock())for(auto& entry:p->trackPublications())state->offer(p.get(),entry.second);
   std::shared_ptr<VideoStream> stream;std::thread reader;
   std::atomic<uint64_t> count{0};auto nextDiscovery=std::chrono::steady_clock::now();
   auto finish=[&]{if(stream)stream->close();if(reader.joinable())reader.join();room.disconnect();};
   try{
    while(!state->stop){
     bool undiscovered=false;{std::lock_guard<std::mutex> l(state->mutex);undiscovered=state->selected.empty();}
     if(undiscovered&&std::chrono::steady_clock::now()>=nextDiscovery){nextDiscovery=std::chrono::steady_clock::now()+200ms;for(auto& weak:room.remoteParticipants())if(auto p=weak.lock())if(p->identity()==expected)for(auto& entry:p->trackPublications())state->offer(p.get(),entry.second);}
     std::vector<std::shared_ptr<RemoteTrackPublication>> offers;std::shared_ptr<Track> t;std::shared_ptr<RemoteTrackPublication> pub;
     {std::lock_guard<std::mutex> l(state->mutex);offers.swap(state->pending);t=state->track;pub=state->pub;}
     for(const auto& p:offers)p->setSubscribed(true);
     if(t&&pub&&!stream){
      pub->setVideoQuality(VideoQuality::HIGH);const auto mime=pub->mimeType();const auto codec=mime=="video/H264"||mime=="video/h264"?"h264":mime=="video/VP8"||mime=="video/vp8"?"vp8":"other";
      VideoStream::Options opts;opts.capacity=2;opts.format=VideoBufferType::I420;stream=VideoStream::fromTrack(t,opts);
      reader=std::thread([state,stream,&count,codec]{try{VideoFrameEvent ev;while(!state->stop&&stream->read(ev)){
       const auto n=++count;if(n==1||n%15==0)std::cout<<"DECODED "<<n<<" "<<ev.frame.width()<<" "<<ev.frame.height()<<" "<<codec<<" "<<ev.timestamp_us<<"\n"<<std::flush;
      }}catch(...){}state->stop=true;});
     }
     std::this_thread::sleep_for(30ms);
    }
   }catch(...){finish();throw;}
   finish();std::cout<<"STOPPED\n"<<std::flush;
  }
  shutdown();return 0;
 }catch(...){if(initialized)shutdown();std::cerr<<"RECEIVER_UNAVAILABLE\n";return 1;}
}
