#pragma once
#include <cstdint>
#include <vector>
#include <cstddef>
namespace housebot::guest {
// H264 Annex B access units may mix 3-/4-byte start codes. WebRTC's depacketizer
// reconstructs 4-byte separators; canonicalize delimiter bytes before official E2EE.
// NAL payload bytes are untouched (emulation-prevention protects payload start codes).
inline std::vector<std::uint8_t> normalize_annexb(const std::vector<std::uint8_t>& in){
 std::vector<std::uint8_t> out;out.reserve(in.size()+16);
 for(std::size_t i=0;i<in.size();){
  if(i+3<in.size()&&in[i]==0&&in[i+1]==0&&in[i+2]==0&&in[i+3]==1){out.insert(out.end(),{0,0,0,1});i+=4;}
  else if(i+2<in.size()&&in[i]==0&&in[i+1]==0&&in[i+2]==1){out.insert(out.end(),{0,0,0,1});i+=3;}
  else out.push_back(in[i++]);
 }
 return out;
}
}

