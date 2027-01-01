#pragma once
#include <atomic>
#include <cstdint>
#include <string>
namespace housebot::guest {
// Owner-local IPC lease, monotonic basis. A missed deadline is terminal; a later
// renewal may not revive an old room/source epoch. Supervisor kills stalled child.
class PublisherLease {
 std::string epoch_; std::atomic<int64_t> until_{0}; std::atomic<uint64_t> last_{0};std::atomic<bool> retired_{false};
 public:
 explicit PublisherLease(std::string epoch):epoch_(std::move(epoch)){}
 bool renew(const std::string& epoch,uint64_t sequence,int64_t now){
  if(retired_||epoch!=epoch_||sequence==0||sequence<=last_||now<0)return false;
  auto prior=until_.load();if(prior>0&&now>=prior){retired_=true;return false;}
  last_=sequence;until_=now+1500000;return true;
 }
 bool active(int64_t now){auto deadline=until_.load();if(retired_||deadline==0)return false;if(now>=deadline){retired_=true;return false;}return true;}
 void stop(){retired_=true;until_=0;}
};
}
