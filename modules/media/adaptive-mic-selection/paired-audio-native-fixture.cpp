#include <livekit/livekit.h>
#include <livekit/room.h>
#include <livekit/room_delegate.h>
#include <livekit/audio_stream.h>
#include <livekit/e2ee.h>
#include <atomic>
#include <chrono>
#include <cmath>
#include <iostream>
#include <mutex>
#include <thread>
using namespace livekit;
using namespace std::chrono;
static long long ms(){return duration_cast<milliseconds>(system_clock::now().time_since_epoch()).count();}
class Receive final:public RoomDelegate {
 std::mutex lock;std::shared_ptr<AudioStream> stream;std::thread worker;std::atomic<bool> done{false};bool started=false;
 public: std::atomic<long> frames{0},samples{0},pulses{0},pubs{0},subs{0};std::atomic<int> lastKind{-1},lastSource{-1},lastEncryption{-1},lastIdentity{0};std::atomic<int> rate{0},channels{0},minFrame{1000000},maxFrame{0};
 bool eligible(const std::shared_ptr<RemoteTrackPublication>& p,RemoteParticipant* who){return p&&who&&who->identity()=="sensor-fixture"&&p->kind()==TrackKind::KIND_AUDIO&&p->source()==TrackSource::SOURCE_MICROPHONE&&p->encryptionType()==EncryptionType::GCM;}
 void trySubscribe(Room& room){auto who=room.remoteParticipant("sensor-fixture").lock();if(!who)return;for(const auto& [sid,p]:who->trackPublications()){if(p){lastKind=int(p->kind());lastSource=int(p->source());lastEncryption=int(p->encryptionType());if(eligible(p,who.get())&&!p->subscribed())p->setSubscribed(true);}}}
 void onTrackPublished(Room&,const TrackPublishedEvent& e)override{pubs++;if(e.publication){lastKind=int(e.publication->kind());lastSource=int(e.publication->source());lastEncryption=int(e.publication->encryptionType());}lastIdentity=e.participant&&e.participant->identity()=="sensor-fixture";if(eligible(e.publication,e.participant))e.publication->setSubscribed(true);}
 void onTrackSubscribed(Room&,const TrackSubscribedEvent& e)override{
  subs++;if(!eligible(e.publication,e.participant))return;std::lock_guard<std::mutex> g(lock);if(started)return;started=true;
  AudioStream::Options o;o.capacity=4;stream=AudioStream::fromTrack(e.track,o);auto s=stream;
  worker=std::thread([this,s]{AudioFrameEvent ev;bool was=false;while(!done&&s->read(ev)){const auto& f=ev.frame;rate=f.sampleRate();channels=f.numChannels();const int n=f.samplesPerChannel();minFrame=std::min(minFrame.load(),n);maxFrame=std::max(maxFrame.load(),n);double sum=0;for(auto x:f.data())sum+=double(x)*x;const auto rms=std::sqrt(sum/std::max<size_t>(1,f.data().size()));bool on=rms>350;frames++;samples+=n;if(on&&!was){pulses++;std::cout<<"{\"edgeMs\":"<<ms()<<"}\n"<<std::flush;}was=on;}});
 }
 void finish(){done=true;{std::lock_guard<std::mutex> g(lock);if(stream)stream->close();}if(worker.joinable())worker.join();}
 ~Receive(){finish();}
};
int main(){
 std::string url,token,key;std::getline(std::cin,url);std::getline(std::cin,token);std::getline(std::cin,key);
 if(url.rfind("ws://127.0.0.1:",0)!=0||token.empty()||key.size()<32)return 2;
 initialize(LogLevel::Error);
 try{
  Receive d;Room room;room.setDelegate(&d);RoomOptions opts;opts.auto_subscribe=false;E2EEOptions e2ee;e2ee.key_provider_options.shared_key=std::vector<uint8_t>(key.begin(),key.end());opts.encryption=e2ee;
  if(!room.connect(url,token,opts))throw std::runtime_error("connect");auto m=room.e2eeManager().lock();if(!m||!m->enabled())throw std::runtime_error("e2ee");std::cout<<"{\"ready\":true}\n"<<std::flush;
  for(int i=0;i<80;i++){std::this_thread::sleep_for(milliseconds(100));d.trySubscribe(room);}d.finish();std::cout<<"{\"frames\":"<<d.frames<<",\"samples\":"<<d.samples<<",\"pulses\":"<<d.pulses<<",\"rate\":"<<d.rate<<",\"channels\":"<<d.channels<<",\"minFrame\":"<<d.minFrame<<",\"maxFrame\":"<<d.maxFrame<<",\"publishedEvents\":"<<d.pubs<<",\"subscribedEvents\":"<<d.subs<<",\"kind\":"<<d.lastKind<<",\"source\":"<<d.lastSource<<",\"encryption\":"<<d.lastEncryption<<",\"identityExact\":"<<d.lastIdentity<<"}\n"<<std::flush;
 }catch(...){shutdown();return 1;}shutdown();return 0;
}

