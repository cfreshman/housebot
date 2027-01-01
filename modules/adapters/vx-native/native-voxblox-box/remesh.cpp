#include <voxblox/core/layer.h>
#include <voxblox/mesh/mesh_integrator.h>
#include <voxblox/io/mesh_ply.h>
#include <voxblox/io/layer_io.h>
#include <chrono>
#include <iostream>
#include <fstream>
#include <algorithm>
#include <vector>
#include <cmath>
#include <cstdint>
using namespace voxblox;
// Same official native protobuf loader path, with explicit binary mode: MSVC's
// text-mode stream treats protobuf tag 0x1a as end-of-file.
bool loadNativeBinary(const std::string& path,Layer<TsdfVoxel>::Ptr* out){
 std::ifstream f(path,std::ios::binary);uint64_t offset=0;uint32_t n=0;
 LayerProto proto;
 if(!f||!utils::readProtoMsgCountFromStream(&f,&n,&offset)||n==0||
    !utils::readProtoMsgFromStream(&f,&proto,&offset)||proto.type()!=getVoxelType<TsdfVoxel>()||
    !(proto.voxel_size()>0)||proto.voxels_per_side()==0)return false;
 *out=aligned_shared<Layer<TsdfVoxel>>(proto);
 return io::LoadBlocksFromStream(n-1,Layer<TsdfVoxel>::BlockMergingStrategy::kProhibit,&f,out->get(),&offset);
}
template<class T>void writeValue(std::ostream& out,T x){out.write(reinterpret_cast<const char*>(&x),sizeof(x));}
bool exportNativeGrid(const Layer<TsdfVoxel>& source,BlockIndexList blocks,const char* path){
 std::ofstream f(path,std::ios::binary);if(!f)return false;
 std::sort(blocks.begin(),blocks.end(),[](const BlockIndex& a,const BlockIndex& b){for(int j=0;j<3;j++){if(a(j)!=b(j))return a(j)<b(j);}return false;});
 const float voxel=source.voxel_size();const uint32_t side=uint32_t(source.voxels_per_side());const float truncation=voxel*3; // exact native source integrator c.default_truncation_distance=voxel*3
 f.write("HBTSDF01",8);writeValue(f,voxel);writeValue(f,side);writeValue(f,truncation);writeValue(f,uint64_t(blocks.size()));
 for(const auto& i:blocks){
  const auto b=source.getBlockPtrByIndex(i);uint32_t count=0;
  for(size_t k=0;k<b->num_voxels();k++){const auto& v=b->getVoxelByLinearIndex(k);if(v.weight>0){if(!std::isfinite(v.weight)||!std::isfinite(v.distance))return false;count++;}}
  for(int j=0;j<3;j++)writeValue(f,int32_t(i(j)));writeValue(f,count);
  for(size_t k=0;k<b->num_voxels();k++){const auto& v=b->getVoxelByLinearIndex(k);if(v.weight<=0)continue;auto idx=b->computeVoxelIndexFromLinearIndex(k);for(int j=0;j<3;j++)writeValue(f,uint16_t(idx(j)));writeValue(f,v.distance);writeValue(f,v.weight);writeValue(f,v.color.r);writeValue(f,v.color.g);writeValue(f,v.color.b);writeValue(f,v.color.a);}
 }
 return bool(f);
}
int main(int argc,char**argv){
 if(argc!=2&&argc!=4)return 1;
 auto start=std::chrono::steady_clock::now();Layer<TsdfVoxel>::Ptr source;
 if(!loadNativeBinary(argv[1],&source))return 2;
 BlockIndexList blocks;source->getAllAllocatedBlocks(&blocks);
 std::vector<float> weights;
 for(const auto& i:blocks){const auto b=source->getBlockPtrByIndex(i);for(size_t k=0;k<b->num_voxels();k++){float w=b->getVoxelByLinearIndex(k).weight;if(w>0&&std::isfinite(w))weights.push_back(w);}}
 if(weights.empty())return 3;
 std::sort(weights.begin(),weights.end());auto quantile=[&](double q){return weights[size_t(q*(weights.size()-1))];};
 float min_weight=0;
 if(argc==4&&std::string(argv[2])=="--export"){if(!exportNativeGrid(*source,blocks,argv[3]))return 6;}
 else if(argc==4){min_weight=std::stof(argv[2]);if(!(min_weight>0&&std::isfinite(min_weight)))return 4;MeshLayer mesh(source->block_size());MeshIntegratorConfig cfg;cfg.integrator_threads=1;cfg.min_weight=min_weight;MeshIntegrator<TsdfVoxel> integrator(cfg,source.get(),&mesh);integrator.generateMesh(false,true);if(!outputMeshLayerAsPly(argv[3],true,mesh))return 5;}
 std::cout<<"{\"blocks\":"<<blocks.size()<<",\"positiveVoxels\":"<<weights.size()<<",\"voxelSize\":"<<source->voxel_size()<<",\"voxelSide\":"<<source->voxels_per_side()<<",\"weightMin\":"<<weights.front()<<",\"weightP01\":"<<quantile(.01)<<",\"weightP05\":"<<quantile(.05)<<",\"weightP10\":"<<quantile(.10)<<",\"weightP25\":"<<quantile(.25)<<",\"weightP50\":"<<quantile(.5)<<",\"weightP90\":"<<quantile(.90)<<",\"weightMax\":"<<weights.back()<<",\"meshMinWeight\":"<<min_weight<<",\"seconds\":"<<std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count()<<"}\n";
}
