#include <octomap/OcTree.h>
#include <octomap/AbstractOcTree.h>
#include <fstream>
#include <iostream>
#include <memory>
#include <cstdint>
#include <cmath>
using namespace octomap;
template<class T> T read(std::istream &s){T x;s.read(reinterpret_cast<char*>(&x),sizeof(x));if(!s)throw std::runtime_error("input truncated");return x;}
int main(int argc,char**argv){
 if(argc!=4)return 1;
 // Official OcTree constructor forces factory registration under MSVC static linking.
 OcTree registration(0.1);
 std::unique_ptr<AbstractOcTree> obj(AbstractOcTree::read(argv[1]));
 auto* tree=dynamic_cast<OcTree*>(obj.get());if(!tree)return 2;
 std::ifstream pts(argv[2],std::ios::binary);auto n=read<uint32_t>(pts);
 std::ofstream out(argv[3],std::ios::binary);size_t occupied=0,free=0,unknown=0;
 for(uint32_t i=0;i<n;i++){
   float x=read<float>(pts),y=read<float>(pts),z=read<float>(pts);
   if(!std::isfinite(x)||!std::isfinite(y)||!std::isfinite(z))return 3;
   const auto* node=tree->search(point3d(x,y,z));uint8_t state=0;
   if(node){if(tree->isNodeOccupied(node)){state=2;occupied++;}else{state=1;free++;}}else unknown++;
   out.write(reinterpret_cast<const char*>(&state),1);
 }
 if(pts.peek()!=std::char_traits<char>::eof()||!out)return 4;
 std::cout<<"{\"points\":"<<n<<",\"occupied\":"<<occupied<<",\"free\":"<<free<<",\"unknown\":"<<unknown<<",\"resolution\":"<<tree->getResolution()<<"}\n";
}
