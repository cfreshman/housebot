#include <voxblox/core/layer.h>
#include <voxblox/integrator/merge_integration.h>
#include <voxblox/mesh/mesh_integrator.h>
#include <voxblox/io/mesh_ply.h>
#include <voxblox/io/layer_io.h>
#include <chrono>
#include <iostream>
using namespace voxblox;
int main(int argc,char**argv){
 if(argc<5)return 1;float voxel=std::stof(argv[1]);Layer<TsdfVoxel> layer(voxel,16);
 auto start=std::chrono::steady_clock::now();
 for(int i=4;i<argc;i++){
  Layer<TsdfVoxel>::Ptr sub;
  if(!io::LoadLayer<TsdfVoxel>(argv[i],&sub))return 2;
  if(std::abs(sub->voxel_size()-voxel)>1e-6 || sub->voxels_per_side()!=16)return 3;
  // Submaps already share the same calibrated candidate map coordinates.
  // Official native weighted layer merge, no additional transform or fitting.
  // The upstream native TSDF integrator writes observed weights but its
  // archived block flag may be false. Native Block::mergeBlock skips false
  // flags. Restore this metadata in the loaded private copy from its actual
  // positive native voxel weight; do not change any SDF value or weight.
  BlockIndexList indices;sub->getAllAllocatedBlocks(&indices);size_t observedBlocks=0,correctedFlags=0;
  for(const auto& ix:indices){auto block=sub->getBlockPtrByIndex(ix);bool observed=false;
    for(size_t k=0;k<block->num_voxels();k++){if(block->getVoxelByLinearIndex(k).weight>0){observed=true;break;}}
    if(observed){observedBlocks++;if(!block->has_data()){block->has_data()=true;correctedFlags++;}}
  }
  std::cerr<<"input "<<i<<" blocks "<<indices.size()<<" observed "<<observedBlocks<<" correctedHasDataFlags "<<correctedFlags<<"\n";
  mergeLayerAintoLayerB(*sub,&layer);
 }
 MeshLayer mesh(layer.block_size());MeshIntegratorConfig cfg;cfg.integrator_threads=1;MeshIntegrator<TsdfVoxel> mesher(cfg,&layer,&mesh);mesher.generateMesh(false,true);
 if(!outputMeshLayerAsPly(argv[2],true,mesh)||!io::SaveLayer(layer,argv[3]))return 4;
 std::cout<<"{\"submapCount\":"<<(argc-4)<<",\"blocks\":"<<layer.getNumberOfAllocatedBlocks()<<",\"seconds\":"<<std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count()<<"}\n";
}
