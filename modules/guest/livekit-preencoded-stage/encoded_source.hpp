#pragma once
#include <cstdint>
#include <string>
#include <vector>
#include <optional>
#include <stdexcept>
#include <functional>
#include <algorithm>

// Staged, SDK-independent owner-local video contract. No audio API, network,
// credential or raw camera acquisition here. Complete native encoded access unit.
namespace housebot::guest {
enum class Codec { H264, VP8, VP9, AV1 };
struct SourceBinding { std::string source_id, source_epoch; Codec codec; unsigned width, height; };
struct AccessUnit {
  SourceBinding binding;
  std::uint64_t sequence;
  std::int64_t source_pts_us;       // original relative media PTS (not exposure UTC)
  std::int64_t observed_mono_us;    // owner monotonic arrival of complete AU
  std::int64_t live_edge_lag_us;    // measured from producer's latest PTS, same epoch
  bool independent_keyframe;
  bool decoder_config_ready;      // H264 keyframe has current SPS/PPS
  bool discontinuity;
  std::vector<std::uint8_t> data;
};
inline bool same_source(const SourceBinding& a,const SourceBinding& b) {
  return a.source_id==b.source_id && a.source_epoch==b.source_epoch &&
    a.codec==b.codec && a.width==b.width && a.height==b.height;
}
class EncodedSource {
public:
  virtual ~EncodedSource()=default;
  // Deadline bounded; no accumulating queue, no audio, no arbitrary user URL.
  virtual std::optional<AccessUnit> next(std::int64_t deadline_mono_us)=0;
  // Upstream feedback only if source has verified control capability.
  virtual bool request_keyframe()=0;
  virtual void close() noexcept=0;
};
enum class Verdict { Send, DropWaitKeyframe, RejectBinding, StopAuthorization };
class FreshnessGate {
  SourceBinding expected_;
  bool need_key_=true;
  std::optional<std::uint64_t> last_sequence_;
  std::optional<std::int64_t> last_pts_;
  const std::int64_t maximum_age_us_;
  const std::size_t maximum_au_bytes_;
public:
  explicit FreshnessGate(SourceBinding expected,std::int64_t max_age_us=200000,
                         std::size_t max_au_bytes=2*1024*1024)
      : expected_(std::move(expected)),maximum_age_us_(max_age_us),maximum_au_bytes_(max_au_bytes) {
    if(expected_.source_id.empty()||expected_.source_epoch.empty()||expected_.width==0||
       expected_.height==0||maximum_age_us_<=0||maximum_au_bytes_==0)
      throw std::invalid_argument("invalid source binding");
  }
  Verdict decide(const AccessUnit& f,std::int64_t now_us,bool authorized) {
    if(!authorized)return Verdict::StopAuthorization;
    if(!same_source(expected_,f.binding))return Verdict::RejectBinding;
    const bool stale=f.observed_mono_us>now_us || now_us-f.observed_mono_us>maximum_age_us_ ||
      f.live_edge_lag_us<0 || f.live_edge_lag_us>maximum_age_us_;
    if(last_pts_ && f.source_pts_us<=*last_pts_)return Verdict::RejectBinding;
    const bool gap=f.discontinuity || (last_sequence_ && f.sequence!=*last_sequence_+1);
    last_sequence_=f.sequence;last_pts_=f.source_pts_us;
    if(stale||gap||f.data.empty()||f.data.size()>maximum_au_bytes_)need_key_=true;
    if(stale||f.data.empty()||f.data.size()>maximum_au_bytes_)return Verdict::DropWaitKeyframe;
    if(need_key_ && (!f.independent_keyframe||
      (expected_.codec==Codec::H264&&!f.decoder_config_ready)))return Verdict::DropWaitKeyframe;
    need_key_=false;return Verdict::Send;
  }
  void dropped_after_gate() noexcept { need_key_=true; }
};
} // namespace housebot::guest

