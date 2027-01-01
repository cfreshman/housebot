#include <octomap/OcTree.h>
#include <octomap/AbstractOcTree.h>
#include <iostream>
#include <memory>
using namespace octomap;
int main(int argc,char**argv){
 if(argc!=3)return 1;
 std::unique_ptr<AbstractOcTree> obj(AbstractOcTree::read(argv[1]));auto* t=dynamic_cast<OcTree*>(obj.get());if(!t)return 2;
 if(!t->writeBinaryConst(argv[2]))return 3;
 OcTree readback(t->getResolution());if(!readback.readBinary(argv[2]))return 4;
 size_t occ=0,free=0,missing=0,disagree=0;for(auto it=t->begin_leafs(),end=t->end_leafs();it!=end;++it){bool state=t->isNodeOccupied(*it);if(state)occ++;else free++;auto* node=readback.search(it.getCoordinate());if(!node)missing++;else if(readback.isNodeOccupied(node)!=state)disagree++;}
 double x,y,z,X,Y,Z;t->getMetricMin(x,y,z);t->getMetricMax(X,Y,Z);double margin=t->getResolution()*4;bool unknown1=t->search(x-margin,y-margin,z-margin)==nullptr,unknown2=readback.search(x-margin,y-margin,z-margin)==nullptr;
 std::cout<<"{\"resolution\":"<<t->getResolution()<<",\"occupiedLeaves\":"<<occ<<",\"freeLeaves\":"<<free<<",\"missingLeafCenter\":"<<missing<<",\"classificationDisagreement\":"<<disagree<<",\"outsideUnknownSource\":"<<(unknown1?"true":"false")<<",\"outsideUnknownReadback\":"<<(unknown2?"true":"false")<<"}\n";
 return missing||disagree||!unknown1||!unknown2?5:0;
}
