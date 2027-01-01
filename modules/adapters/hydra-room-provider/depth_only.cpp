#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <opencv2/core.hpp>
#include <hydra/common/global_info.h>
#include <hydra/active_window/active_window_output.h>
#include <hydra/input/camera.h>
#include <hydra/input/input_data.h>
#include <hydra/reconstruction/projective_integrator.h>
#include <hydra/reconstruction/mesh_integrator.h>
#include <hydra/frontend/gvd_place_extractor.h>
#include <hydra/backend/update_rooms_functor.h>
#include <hydra/common/shared_dsg_info.h>
#include <hydra/backend/update_functions.h>
namespace fs=std::filesystem;
int main(int argc,char** argv){
 if(argc!=3)throw std::runtime_error("usage: native_depth_room INPUT OUTPUT");
 fs::path input=argv[1],output=argv[2];fs::create_directories(output);
 hydra::PipelineConfig globals;globals.default_num_threads=2;globals.mesh.with_labels=false;globals.mesh.with_first_seen_stamps=false;
 globals.map_window=config::VirtualConfig<hydra::VolumetricWindow>{};globals.map_window.setOptional();
 hydra::GlobalInfo::init(globals);
 hydra::VolumetricMap::Config map_config;map_config.with_semantics=false;map_config.with_tracking=false;
 hydra::VolumetricMap map(map_config);
 hydra::ProjectiveIntegrator::Config pc;pc.num_threads=2;
 hydra::ProjectiveIntegrator projective(pc);
 std::ifstream frames(input/"frames.tsv");
 uint64_t stamp=0,last=0;int w,h,accepted=0;double fx,fy,cx,cy,low,high,x,y,z,qw,qx,qy,qz;std::string depth;
 Eigen::Vector3d last_pos=Eigen::Vector3d::Zero();Eigen::Quaterniond last_rotation=Eigen::Quaterniond::Identity();
 while(frames>>stamp>>depth>>w>>h>>fx>>fy>>cx>>cy>>low>>high>>x>>y>>z>>qw>>qx>>qy>>qz){
  if(!stamp||stamp<=last||w<=0||h<=0||!(low>0&&high>low))throw std::runtime_error("bad frame manifest");last=stamp;
  hydra::Camera::Config cfg;cfg.width=w;cfg.height=h;cfg.fx=fx;cfg.fy=fy;cfg.cx=cx;cfg.cy=cy;cfg.min_range=low;cfg.max_range=high;cfg.extrinsics=hydra::IdentitySensorExtrinsics::Config();
  auto camera=std::make_shared<hydra::Camera>(cfg,"exact_calibrated_depth");
  hydra::InputData data(camera);data.timestamp_ns=stamp;data.world_T_body=Eigen::Isometry3d::Identity();data.world_T_body.translation()=last_pos=Eigen::Vector3d(x,y,z);last_rotation=Eigen::Quaterniond(qw,qx,qy,qz);data.world_T_body.linear()=last_rotation.toRotationMatrix();
  data.depth_image=cv::Mat(h,w,CV_32FC1);
  std::ifstream in(input/depth,std::ios::binary);if(!in.read(reinterpret_cast<char*>(data.depth_image.data),data.depth_image.total()*data.depth_image.elemSize())||in.peek()!=EOF)throw std::runtime_error("bad immutable raster length");
  // Native camera and projective integration support color-free geometry.
  if(!camera->finalizeRepresentations(data,false))throw std::runtime_error("invalid native camera data");
  projective.updateMap(data,map,true,cv::Mat()); ++accepted;
  if(accepted%10==0)std::cout<<"FRAMES "<<accepted<<" tsdf_blocks "<<map.getTsdfLayer().numBlocks()<<std::endl;
 }
 if(!frames.eof()||!accepted)throw std::runtime_error("empty/bad manifest");
 hydra::MeshIntegrator mesh(hydra::MeshIntegratorConfig{});mesh.generateMesh(map,false,false);
 auto dsg=hydra::GlobalInfo::instance().createSharedDsg();
 hydra::GvdPlaceExtractor places(hydra::GvdPlaceExtractor::Config{});
 hydra::ActiveWindowOutput update;update.timestamp_ns=last;update.world_t_body=last_pos;update.world_R_body=last_rotation;update.setMap(map);
 places.detect(update);places.updateGraph(last,*dsg->graph);
 auto original=dsg->graph->clone();hydra::UpdateRoomsFunctor rooms(hydra::UpdateRoomsFunctor::Config{});hydra::UpdateInfo::ConstPtr info(new hydra::UpdateInfo);rooms.call(*original,*dsg,info);
 auto n=[&](const std::string& layer){auto l=dsg->graph->findLayer(layer);return l?l->numNodes():size_t(0);};
 dsg->graph->save(output/"native-dsg.json",false);
 std::cout<<"RESULT accepted "<<accepted<<" tsdf_blocks "<<map.getTsdfLayer().numBlocks()<<" places "<<n(spark_dsg::DsgLayers::PLACES)<<" rooms "<<n(spark_dsg::DsgLayers::ROOMS)<<" edges "<<dsg->graph->numEdges()<<" semantics "<<map.hasSemantics()<<std::endl;
}
