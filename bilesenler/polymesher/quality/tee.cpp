// Synthetic test geometry in mm. Run in a scratch directory.
#include <gmsh.h>
#include <iostream>
int main() {
    gmsh::initialize(0,nullptr,false);
    gmsh::model::add("tee");
    namespace occ=gmsh::model::occ;
    int a=occ::addCylinder(-15,0,0,30,0,0,5);
    int b=occ::addCylinder(0,0,0,0,14,0,3);
    gmsh::vectorpair out;
    std::vector<gmsh::vectorpair> ancestry;
    occ::fuse({{3,a}},{{3,b}},out,ancestry);
    occ::synchronize();
    gmsh::write("tee.step");
    gmsh::clear();
    gmsh::open("tee.step");
    gmsh::model::getEntities(out,2);
    for(auto [dim,id]:out){
        std::string kind;
        gmsh::model::getType(dim,id,kind);
        double x,y,z;
        occ::getCenterOfMass(dim,id,x,y,z);
        std::cout<<id<<" "<<kind<<" "<<x<<" "<<y<<" "<<z<<"\n";
    }
    gmsh::finalize();
}
