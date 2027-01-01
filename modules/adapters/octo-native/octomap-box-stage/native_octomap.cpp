#include <octomap/OcTree.h>
#include <fstream>
#include <iostream>
#include <cstdint>
#include <chrono>
using namespace octomap;
template<class T> T read(std::istream &s){T x;s.read(reinterpret_cast<char*>(&x),sizeof(x));if(!s)throw std::runtime_error("input truncated");return x;}
point3d p3(std::istream &s){float x=read<float>(s),y=read<float>(s),z=read<float>(s);return point3d(x,y,z);}
int main(int argc,char**argv){
 if(argc!=6)return 1;
 OcTree tree(std::stod(argv[1]));std::ifstream scans(argv[2],std::ios::binary);auto n=read<uint32_t>(scans);auto start=std::chrono::steady_clock::now();
 for(uint32_t i=0;i<n;i++){auto o=p3(scans);auto m=read<uint32_t>(scans);Pointcloud c;c.reserve(m);for(uint32_t j=0;j<m;j++)c.push_back(p3(scans));tree.insertPointCloud(c,o,-1,true,true);}
 tree.updateInnerOccupancy();tree.prune();size_t occupied=0,free=0;for(auto it=tree.begin_leafs(),end=tree.end_leafs();it!=end;++it)if(tree.isNodeOccupied(*it))occupied++;else free++;
 if(!tree.write(argv[4]))return 2;
 std::cerr<<"nodes "<<tree.size()<<" occupied "<<occupied<<" free "<<free<<" seconds "<<std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count()<<"\n";
 std::ifstream rays(argv[3],std::ios::binary);std::ofstream out(argv[5],std::ios::binary);auto nR=read<uint32_t>(rays);
 for(uint32_t i=0;i<nR;i++){auto origin=p3(rays),dir=p3(rays);auto maxRange=read<float>(rays);point3d hit;for(bool skipUnknown:{false,true}){float result[4]={0,0,0,0};if(tree.castRay(origin,dir,hit,skipUnknown,maxRange)){result[0]=1;result[1]=hit.x();result[2]=hit.y();result[3]=hit.z();}out.write(reinterpret_cast<const char*>(result),sizeof(result));}}
}
