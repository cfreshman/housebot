// Exact typed TSDF exchange adapter: read source native observed grid, then use
// official Hydra native mesh integration, GVD place extraction and room finder.
// No new reconstruction, resampling, coordinate conversion or semantic labels.
#include <cstdint>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <set>
#include <tuple>
#include <hydra/common/global_info.h>
#include <hydra/active_window/active_window_output.h>
#include <hydra/reconstruction/volumetric_map.h>
#include <hydra/reconstruction/mesh_integrator.h>
#include <hydra/frontend/gvd_place_extractor.h>
#include <hydra/backend/update_rooms_functor.h>
#include <hydra/backend/update_functions.h>
namespace fs=std::filesystem;
template<class T> T rd(std::istream& f){T v;if(!f.read(reinterpret_cast<char*>(&v),sizeof(v)))throw std::runtime_error("short typed voxel exchange");return v;}
int main(int argc,char**argv){
 if(argc!=12)throw std::runtime_error("usage: import-tsdf GRID OUTPUT STAMP X Y Z QW QX QY QZ FRAME_TAG");
 fs::path grid=argv[1],out=argv[2];fs::create_directories(out);std::ifstream in(grid,std::ios::binary);char magic[8];if(!in.read(magic,8)||std::string(magic,8)!="HBTSDF01")throw std::runtime_error("wrong typed exchange version");
 hydra::VolumetricMap::Config cfg;cfg.voxel_size=rd<float>(in);cfg.voxels_per_side=rd<uint32_t>(in);cfg.truncation_distance=rd<float>(in);auto block_count=rd<uint64_t>(in);cfg.with_semantics=false;cfg.with_tracking=false;if(!(cfg.voxel_size>0&&cfg.truncation_distance>0&&cfg.voxels_per_side>0&&block_count>0))throw std::runtime_error("bad exact grid dimensions");
 hydra::PipelineConfig global;global.default_num_threads=2;global.mesh.with_labels=false;global.mesh.with_first_seen_stamps=false;global.map_window=config::VirtualConfig<hydra::VolumetricWindow>{};global.map_window.setOptional();hydra::GlobalInfo::init(global);
 hydra::VolumetricMap map(cfg);uint64_t count=0;std::set<std::tuple<int32_t,int32_t,int32_t>> blocks;
 for(uint64_t b=0;b<block_count;++b){auto bx=rd<int32_t>(in),by=rd<int32_t>(in),bz=rd<int32_t>(in);auto observed=rd<uint32_t>(in);if(!blocks.emplace(bx,by,bz).second||observed>cfg.voxels_per_side*cfg.voxels_per_side*cfg.voxels_per_side)throw std::runtime_error("duplicate/invalid block");auto& block=map.getTsdfLayer().allocateBlock(hydra::BlockIndex(bx,by,bz));
  for(uint32_t i=0;i<observed;++i){auto ix=rd<uint16_t>(in),iy=rd<uint16_t>(in),iz=rd<uint16_t>(in);auto dist=rd<float>(in),weight=rd<float>(in);auto r=rd<uint8_t>(in),g=rd<uint8_t>(in),bl=rd<uint8_t>(in),a=rd<uint8_t>(in);hydra::VoxelIndex index(ix,iy,iz);if(!block.isValidVoxelIndex(index)||!std::isfinite(dist)||!std::isfinite(weight)||!(weight>0))throw std::runtime_error("bad exact voxel record");auto& voxel=block.getVoxel(index);if(voxel.weight>0)throw std::runtime_error("duplicate observed voxel");voxel.distance=dist;voxel.weight=weight;voxel.color=spark_dsg::Color(r,g,bl,a);++count;}
  block.setUpdated();
 }
 if(in.peek()!=EOF||!count||map.getTsdfLayer().numBlocks()!=block_count)throw std::runtime_error("typed grid incomplete");
 // Keep all native default geometric length ratios relative to the actual input
 // voxel size. Input coordinates remain unchanged, unscaled source map units.
 const double scale=static_cast<double>(cfg.voxel_size)/static_cast<double>(hydra::VolumetricMap::Config{}.voxel_size);
 hydra::GvdPlaceExtractor::Config pc;pc.gvd.max_distance_m*=scale;pc.gvd.min_distance_m*=scale;pc.gvd.min_diff_m*=scale;pc.gvd.voronoi_config.min_distance_m*=scale;pc.graph.compression_distance_m*=scale;pc.graph.min_node_distance_m*=scale;pc.graph.min_edge_distance_m*=scale;pc.graph.node_merge_distance_m*=scale;pc.graph.overlap_edges.min_clearance_m*=scale;pc.graph.freespace_edges.min_clearance_m*=scale;pc.graph.freespace_edges.max_length_m*=scale;pc.freespace_config.min_clearance_m*=scale;pc.freespace_config.max_length_m*=scale;pc.node_tolerance*=scale;pc.edge_tolerance*=scale;
 if(!(pc.gvd.min_distance_m<cfg.truncation_distance))throw std::runtime_error("source TSDF truncation does not support native GVD default relative profile");
 hydra::RoomFinderConfig rc;rc.min_dilation_m*=scale;rc.max_dilation_m*=scale;rc.min_window_size*=scale;rc.min_lifetime_length_m*=scale;rc.dilation_diff_threshold_m*=scale;
 hydra::MeshIntegrator mesh(hydra::MeshIntegratorConfig{});mesh.generateMesh(map,false,false);
 auto dsg=hydra::GlobalInfo::instance().createSharedDsg();hydra::ActiveWindowOutput update;update.timestamp_ns=std::stoull(argv[3]);update.world_t_body=Eigen::Vector3d(std::stod(argv[4]),std::stod(argv[5]),std::stod(argv[6]));update.world_R_body=Eigen::Quaterniond(std::stod(argv[7]),std::stod(argv[8]),std::stod(argv[9]),std::stod(argv[10]));update.setMap(map);
 hydra::GvdPlaceExtractor places(pc);places.detect(update);places.updateGraph(update.timestamp_ns,*dsg->graph);auto original=dsg->graph->clone();hydra::UpdateRoomsFunctor rooms(hydra::UpdateRoomsFunctor::Config{rc});hydra::UpdateInfo::ConstPtr info(new hydra::UpdateInfo);rooms.call(*original,*dsg,info);
 dsg->graph->save(out/"native-dsg.json",false);auto n=[&](const std::string& layer){auto l=dsg->graph->findLayer(layer);return l?l->numNodes():size_t(0);};
 std::cout<<"GRID voxel_size "<<cfg.voxel_size<<" side "<<cfg.voxels_per_side<<" truncation "<<cfg.truncation_distance<<" profile_scale "<<scale<<" frame_tag "<<argv[11]<<std::endl;
 std::cout<<"RESULT blocks "<<block_count<<" observed_voxels "<<count<<" places "<<n(spark_dsg::DsgLayers::PLACES)<<" rooms "<<n(spark_dsg::DsgLayers::ROOMS)<<" edges "<<dsg->graph->numEdges()<<" semantics "<<map.hasSemantics()<<std::endl;return 0;
}
