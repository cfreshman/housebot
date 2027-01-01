#include <voxblox/core/layer.h>
#include <voxblox/integrator/tsdf_integrator.h>
#include <voxblox/integrator/esdf_integrator.h>
#include <voxblox/mesh/mesh_integrator.h>
#include <voxblox/io/mesh_ply.h>
#include <voxblox/io/layer_io.h>
#include <chrono>
#include <fstream>
#include <iostream>
#include <cstdint>
#include <memory>
using namespace voxblox;
template<class T> T read(std::istream &s){T x;s.read(reinterpret_cast<char*>(&x),sizeof(x));if(!s)throw std::runtime_error("input truncated");return x;}
int main(int argc,char**argv){
 if(argc!=7)return 1;
 const float voxel=std::stof(argv[1]);const std::string mode=argv[2];std::ifstream scans(argv[3],std::ios::binary);
 const uint32_t n=read<uint32_t>(scans);const float maxray=read<float>(scans);
 Layer<TsdfVoxel> layer(voxel,16);TsdfIntegratorBase::Config c;c.default_truncation_distance=voxel*3;c.integrator_threads=1;c.max_ray_length_m=maxray;c.min_ray_length_m=voxel;c.voxel_carving_enabled=false;c.allow_clear=false;
 std::shared_ptr<TsdfIntegratorBase> integ;
 if(mode=="merged")integ=std::make_shared<MergedTsdfIntegrator>(c,&layer);
 else if(mode=="fast")integ=std::make_shared<FastTsdfIntegrator>(c,&layer);
 else if(mode=="simple")integ=std::make_shared<SimpleTsdfIntegrator>(c,&layer);else return 2;
 auto start=std::chrono::steady_clock::now();size_t total=0;
 for(uint32_t i=0;i<n;i++){
  Eigen::Matrix4f T=Eigen::Matrix4f::Identity();for(int r=0;r<3;r++)for(int k=0;k<4;k++)T(r,k)=read<float>(scans);
  Transformation pose(T);auto m=read<uint32_t>(scans);Pointcloud xyz;Colors colors;xyz.reserve(m);colors.reserve(m);
  for(uint32_t j=0;j<m;j++){float x=read<float>(scans),y=read<float>(scans),z=read<float>(scans);uint8_t r=read<uint8_t>(scans),g=read<uint8_t>(scans),b=read<uint8_t>(scans);xyz.emplace_back(x,y,z);colors.emplace_back(r,g,b);}
  integ->integratePointCloud(pose,xyz,colors);total+=m;
 }
 auto integration=std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count();
 MeshLayer mesh(layer.block_size());MeshIntegratorConfig mc;mc.integrator_threads=1;MeshIntegrator<TsdfVoxel> mesher(mc,&layer,&mesh);mesher.generateMesh(false,true);
 if(!outputMeshLayerAsPly(argv[4],true,mesh))return 3;
 if(!io::SaveLayer(layer,argv[5]))return 4;
 // Standard ESDF output, only when requested by caller; no claim of free space
 // from a surface-only TSDF. Preserve unscaled source coordinate system.
 if(std::string(argv[6])!="-"){
  Layer<EsdfVoxel> esdf(voxel,16);EsdfIntegrator::Config ec;ec.max_distance_m=voxel*20;EsdfIntegrator ei(ec,&layer,&esdf);ei.updateFromTsdfLayerBatch();if(!io::SaveLayer(esdf,argv[6]))return 5;
 }
 std::cout<<"{\"points\":"<<total<<",\"views\":"<<n<<",\"blocks\":"<<layer.getNumberOfAllocatedBlocks()<<",\"integrationSeconds\":"<<integration<<",\"totalSeconds\":"<<std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count()<<"}\n";
}
