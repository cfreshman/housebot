// Candidate C++ SDK adapter. Source-only, not built against LiveKit yet.
// Requires official C++ SDK >=1.11 (prefer audited >=1.12 and test exact binary).
#include "encoded_source.hpp"
#include "annexb.hpp"
#include <livekit/livekit.h>
#include <livekit/encoded_video_source.h>
#include <memory>
#include <chrono>
#include <stdexcept>

namespace housebot::guest {
static livekit::VideoCodec sdk_codec(Codec c) {
  switch(c) {
    case Codec::H264:return livekit::VideoCodec::H264;
    case Codec::VP8:return livekit::VideoCodec::VP8;
    case Codec::VP9:return livekit::VideoCodec::VP9;
    case Codec::AV1:return livekit::VideoCodec::AV1;
  }
  throw std::invalid_argument("unsupported source codec");
}
// Caller is the existing owner-local Guest worker's isolated publisher process.
// It must already connect this Room with the exact source-room/epoch publisher
// admission, owner-local key configured and no remote subscription. This never
// connects to any arbitrary URL or creates a service or microphone track.
int publish_single_verified_source(livekit::Room& room,EncodedSource& source,
                                     const SourceBinding& expected,
                                     const std::function<bool()>& authorized,
                                     const std::function<std::int64_t()>& mono_now_us, const std::function<void(std::uint64_t,std::size_t,bool)>& onAccepted) {
  struct End { livekit::Room& r;EncodedSource& s;~End(){s.close();try{r.disconnect();}catch(...){}} } end{room,source};
  if(!authorized())return 8;
  auto manager=room.e2eeManager().lock();
  if(!manager||manager->keyProvider().expired())throw std::runtime_error("E2EE key manager required");
  manager->setEnabled(true);
  if(!manager->enabled())throw std::runtime_error("E2EE required");
  auto lp=room.localParticipant().lock();
  if(!lp)throw std::runtime_error("publisher room not available");
  auto encoded=std::make_shared<livekit::EncodedVideoSource>(sdk_codec(expected.codec),expected.width,expected.height);
  // Only one video track in this capability-specific room, never an audio track.
  auto track=lp->publishVideoTrack("authorized-video",encoded,livekit::TrackSource::SOURCE_CAMERA);
  if(!track)throw std::runtime_error("could not publish encoded video");
  lp.reset();
  FreshnessGate gate(expected);
  std::int64_t last_key_request=0;
  std::optional<std::int64_t> first_pts,first_mono;
  while(authorized()&&manager->enabled()) {
    auto f=source.next(mono_now_us()+1250000);
    if(!authorized()||!manager->enabled())break;
    if(!f)continue;
    const auto now=mono_now_us();
    const auto decision=gate.decide(*f,now,authorized());
    if(decision==Verdict::StopAuthorization)return 8; if(decision==Verdict::RejectBinding)return 9;
    if(decision==Verdict::DropWaitKeyframe){
      if(now-last_key_request>=500000){source.request_keyframe();last_key_request=now;}
      continue;
    }
    auto feedback=encoded->takeFeedback();
    if(feedback.keyframe_requested&&now-last_key_request>=500000){source.request_keyframe();last_key_request=now;}
    // The upstream PTS is source-relative, not physical capture UTC. Anchor its
    // cadence to owner monotonic at first accepted AU; never claim exposure time.
    if(!first_pts){first_pts=f->source_pts_us;first_mono=now;}
    livekit::EncodedVideoSource::Frame frame;
    frame.data=expected.codec==Codec::H264?normalize_annexb(f->data):std::move(f->data);
    frame.width=expected.width;frame.height=expected.height;
    frame.is_keyframe=f->independent_keyframe;
    frame.timestamp_us=*first_mono+f->source_pts_us-*first_pts;
    if(!authorized()||!manager->enabled())break;
    if(!encoded->captureFrame(frame)){
      gate.dropped_after_gate();
      if(now-last_key_request>=500000){source.request_keyframe();last_key_request=now;}
    }else if(onAccepted){onAccepted(f->sequence,frame.data.size(),frame.is_keyframe);}
  }
  return !manager->enabled()?10:8;
}
} // namespace housebot::guest



