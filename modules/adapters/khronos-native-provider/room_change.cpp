// Candidate-only input adapter for the published Khronos v1 native background detector.
// Input points and times are immutable source evidence prepared locally; no inference algorithm here.
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <set>
#include <stdexcept>
#include <vector>
#include <hydra/common/global_info.h>
#include <khronos/backend/change_detection/ray_verificator.h>
#include <khronos/backend/change_detection/ray_change_detector.h>
#include <khronos/backend/change_detection/background/ray_background_change_detector.h>
using namespace khronos; using namespace spark_dsg; namespace fs=std::filesystem;
template<class T> void read(std::istream& f,T& x){if(!f.read(reinterpret_cast<char*>(&x),sizeof(x)))throw std::runtime_error("short binary input");}
static const char* state(ChangeState s){return s==ChangeState::kAbsent?"absent":s==ChangeState::kPersistent?"persistent":"unobserved";}
int main(int argc,char**argv){
 if(argc!=4)throw std::runtime_error("usage: room_change INPUT OUTPUT default|M36");fs::path p=argv[1],out=argv[2];const bool m36=std::string(argv[3])=="M36";if(!m36&&std::string(argv[3])!="default")throw std::runtime_error("unknown native profile");
 hydra::PipelineConfig global;global.default_num_threads=2;hydra::GlobalInfo::init(global);
 RayVerificator::Config vc;RayChangeDetector::Config cc;RayBackgroundChangeDetector::Config bc;
 if(m36){vc.block_size=.5f;vc.radial_tolerance=.08f;vc.depth_tolerance=.3f;cc.temporal_resolution=5.f;cc.window_size=5;cc.absence_confidence=.6f;cc.presence_confidence=.5f;bc.time_filtering_threshold=3.f;}
 auto d=std::make_shared<DynamicSceneGraph>();auto mesh=std::make_shared<Mesh>(true,true,true,true);const auto layer=d->getLayerKey(DsgLayers::AGENTS)->layer;
 std::ifstream mf(p/"frames.tsv");uint64_t stamp=0,begin=0,last=0,total=0;size_t count=0;float px,py,pz,qw,qx,qy,qz;std::string name;uint32_t n;
 while(mf>>stamp>>name>>px>>py>>pz>>qw>>qx>>qy>>qz>>n){
  if(!stamp||stamp<=last||!n)throw std::runtime_error("invalid capture frame order");if(!begin)begin=stamp;last=stamp;
  NodeSymbol id(vc.prefix.key,count++);auto att=std::make_unique<AgentNodeAttributes>(std::chrono::nanoseconds(stamp),Eigen::Quaterniond(qw,qx,qy,qz),Eigen::Vector3d(px,py,pz),id);if(!d->emplaceNode(layer,id,std::move(att),vc.prefix.key))throw std::runtime_error("native pose insertion failed");
  std::ifstream points(p/name,std::ios::binary);if(!points)throw std::runtime_error("missing immutable ray file");mesh->resizeVertices(total+n);
  for(uint32_t i=0;i<n;++i){float x,y,z;read(points,x);read(points,y);read(points,z);Eigen::Vector3f xyz(x,y,z);if(!xyz.allFinite())throw std::runtime_error("nonfinite ray");mesh->setPos(total+i,xyz);mesh->setTimestamp(total+i,stamp);mesh->setFirstSeenTimestamp(total+i,stamp);mesh->setColor(total+i,Color(0,0,0));mesh->setLabel(total+i,0);}
  if(points.peek()!=EOF)throw std::runtime_error("unexpected ray file suffix");total+=n;
 }
 if(!mf.eof()||!count)throw std::runtime_error("bad current manifest");d->setMesh(mesh);
 auto verifier=std::make_shared<RayVerificator>(vc);verifier->setDsg(d);auto change=std::make_shared<RayChangeDetector>(cc);RayBackgroundChangeDetector detector(bc,verifier,change);
 auto query=std::make_shared<DynamicSceneGraph>();auto qm=std::make_shared<Mesh>(true,true,true,true);
 std::ifstream qf(p/"queries.tsv");std::vector<uint64_t> ids, prior_bounds;std::vector<std::string> groups;std::set<uint64_t> unique;float x,y,z;uint64_t id,upper;std::string group;
 while(qf>>id>>group>>upper>>x>>y>>z){if(!unique.insert(id).second||upper>=begin)throw std::runtime_error("historical query not strictly prior to latest capture");Eigen::Vector3f xyz(x,y,z);if(!xyz.allFinite())throw std::runtime_error("nonfinite query");auto i=ids.size();ids.push_back(id);prior_bounds.push_back(upper);groups.push_back(group);qm->resizeVertices(i+1);qm->setPos(i,xyz);qm->setTimestamp(i,upper);qm->setFirstSeenTimestamp(i,upper);qm->setColor(i,Color(0,0,0));qm->setLabel(i,0);}
 if(!qf.eof()||ids.empty())throw std::runtime_error("bad historical manifest");query->setMesh(qm);
 auto start=std::chrono::steady_clock::now();BackgroundChanges states;detector.detectChanges(*query,states);if(states.size()!=ids.size())throw std::runtime_error("native result mismatch");
 std::ofstream rows(out);if(!rows)throw std::runtime_error("cannot create candidate receipt");rows<<"point_id\tgroup\tnative_state\tpresent_rays\tabsent_rays\toccluded_rays\tnonoverlap_rays\n";
 std::map<std::string,std::map<std::string,size_t>> sums;size_t unknown_invalid=0;
 for(size_t i=0;i<ids.size();++i){RayVerificator::CheckDetails detail;auto v=verifier->check(qm->pos(i),std::max(begin,prior_bounds[i]+uint64_t(bc.time_filtering_threshold*1e9)),last,&detail);auto occ=std::count(detail.result.begin(),detail.result.end(),RayVerificator::CheckDetails::Result::kOccludded);auto none=std::count(detail.result.begin(),detail.result.end(),RayVerificator::CheckDetails::Result::kNoOverlap);if(v.present.empty()&&v.absent.empty()&&states[i]!=ChangeState::kUnobserved)++unknown_invalid;
  sums[groups[i]][state(states[i])]++;rows<<ids[i]<<'\t'<<groups[i]<<'\t'<<state(states[i])<<'\t'<<v.present.size()<<'\t'<<v.absent.size()<<'\t'<<occ<<'\t'<<none<<'\n';}
 std::cout<<"profile "<<argv[3]<<" frames "<<count<<" rays "<<total<<" queries "<<ids.size()<<" first "<<begin<<" last "<<last<<" seconds "<<std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count()<<" unobserved_without_evidence_errors "<<unknown_invalid<<'\n';for(auto&[g,ss]:sums)for(auto&[st,n]:ss)std::cout<<g<<' '<<st<<' '<<n<<'\n';return unknown_invalid?1:0;
}
