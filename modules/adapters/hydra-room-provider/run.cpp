// Existing exact calibrated depth/pose packet adapter for native Hydra geometry,
// GVD places and RoomFinder. No custom graph extraction or room classifier.
#include <chrono>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <opencv2/core.hpp>
#include <hydra/common/global_info.h>
#include <hydra/active_window/reconstruction_module.h>
#include <hydra/active_window/active_window_output.h>
#include <hydra/input/camera.h>
#include <hydra/input/input_packet.h>
#include <hydra/input/sensor_input_packet.h>
#include <hydra/frontend/gvd_place_extractor.h>
#include <hydra/backend/update_rooms_functor.h>
#include <hydra/common/shared_dsg_info.h>
#include <hydra/backend/update_functions.h>
namespace fs=std::filesystem;
void read_image(const fs::path& f,cv::Mat& image) {
 std::ifstream in(f,std::ios::binary);if(!in.read(reinterpret_cast<char*>(image.data),image.total()*image.elemSize())||in.peek()!=EOF)throw std::runtime_error("bad immutable raster length");
}
int main(int argc,char** argv){
 if(argc!=3)throw std::runtime_error("usage: native-room-graph INPUT OUTPUT");fs::path input=argv[1],output=argv[2];fs::create_directories(output);
 hydra::PipelineConfig globals;globals.default_num_threads=2;globals.mesh.with_labels=false;globals.mesh.with_first_seen_stamps=false;
 globals.map_window=config::VirtualConfig<hydra::VolumetricWindow>{};globals.map_window.setOptional(); // full immutable input, no rolling active window
 hydra::GlobalInfo::init(globals);
 hydra::ReconstructionModule::Config config;config.volumetric_map.with_semantics=false;config.volumetric_map.with_tracking=false;config.full_update_separation_s=0.0;
 hydra::ReconstructionModule native(config,nullptr);
 std::ifstream frames(input/"frames.tsv");uint64_t stamp=0,last=0;int w,h,accepted=0;double fx,fy,cx,cy,low,high,x,y,z,qw,qx,qy,qz;std::string depth,aux,mode;
 Eigen::Vector3d last_pos=Eigen::Vector3d::Zero();Eigen::Quaterniond last_rotation=Eigen::Quaterniond::Identity();
 while(frames>>stamp>>depth>>aux>>mode>>w>>h>>fx>>fy>>cx>>cy>>low>>high>>x>>y>>z>>qw>>qx>>qy>>qz){
  if(!stamp||stamp<=last||w<=0||h<=0||!(low>0&&high>low))throw std::runtime_error("bad frame manifest");last=stamp;
  hydra::Camera::Config camera;camera.width=w;camera.height=h;camera.fx=fx;camera.fy=fy;camera.cx=cx;camera.cy=cy;camera.min_range=low;camera.max_range=high;camera.extrinsics=hydra::IdentitySensorExtrinsics::Config();
  const auto sensor=std::string("exact_calibrated_camera_")+std::to_string(accepted);hydra::GlobalInfo::instance().setSensor(std::make_shared<hydra::Camera>(camera,sensor));
  cv::Mat d(h,w,CV_32FC1);read_image(input/depth,d);
  auto packet=std::make_shared<hydra::InputPacket>();packet->timestamp_ns=stamp;packet->world_t_body=last_pos=Eigen::Vector3d(x,y,z);packet->world_R_body=last_rotation=Eigen::Quaterniond(qw,qx,qy,qz);
  auto data=std::make_unique<hydra::ImageInputPacket>(stamp,sensor);data->depth=d;
  if(mode=="rgb8"){cv::Mat image(h,w,CV_8UC3);read_image(input/aux,image);data->color=image;data->color_is_bgr=false;}
  else if(mode=="labels8"){cv::Mat labels(h,w,CV_8UC1);read_image(input/aux,labels);data->labels=labels;}
  else throw std::runtime_error("actual RGB or labels required by upstream ImageInputPacket");
  packet->sensor_input=std::move(data);if(!native.step(packet))throw std::runtime_error("upstream reconstruction rejected input");++accepted;
  if(accepted%10==0)std::cout<<"FRAMES "<<accepted<<" tsdf_blocks "<<native.map().getTsdfLayer().numBlocks()<<std::endl;
 }
 if(!frames.eof()||!accepted)throw std::runtime_error("empty/bad manifest");
 auto dsg=hydra::GlobalInfo::instance().createSharedDsg();
 hydra::GvdPlaceExtractor places(hydra::GvdPlaceExtractor::Config{});
 hydra::ActiveWindowOutput update;update.timestamp_ns=last;update.world_t_body=last_pos;update.world_R_body=last_rotation;update.setMap(native.map());
 places.detect(update);places.updateGraph(last,*dsg->graph);
 auto original=dsg->graph->clone();hydra::UpdateRoomsFunctor rooms(hydra::UpdateRoomsFunctor::Config{});hydra::UpdateInfo::ConstPtr info(new hydra::UpdateInfo);rooms.call(*original,*dsg,info);
 auto n=[&](const std::string& layer){auto l=dsg->graph->findLayer(layer);return l?l->numNodes():size_t(0);};
 dsg->graph->save(output/"native-dsg.json",false);
 std::cout<<"RESULT accepted "<<accepted<<" tsdf_blocks "<<native.map().getTsdfLayer().numBlocks()<<" places "<<n(spark_dsg::DsgLayers::PLACES)<<" rooms "<<n(spark_dsg::DsgLayers::ROOMS)<<" edges "<<dsg->graph->numEdges()<<" semantics "<<native.map().hasSemantics()<<std::endl;
 return 0;
}
