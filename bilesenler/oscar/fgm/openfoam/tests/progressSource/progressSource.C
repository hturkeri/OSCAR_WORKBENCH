#include "FGMTable.H"
#include <fstream>
#include <iomanip>
int main(int argc,char** argv)
{
    if(argc!=4)return 2;
    Foam::FGMTable tab(argv[1]);std::ifstream in(argv[2]);std::ofstream out(argv[3]);
    out<<std::setprecision(17);
    double z,v,C,h,dt,rho;
    while(in>>z>>v>>C>>h>>dt>>rho)
    {
        auto q=tab.coordinates(z,v,C,h);
        double u=tab.lookup(tab.field("C_u"),q.z,q.g,0,0);
        double b=tab.lookup(tab.field("C_b"),q.z,q.g,0,0);
        double raw=tab.lookup(tab.field("omega_C_kg_m3_s"),q.z,q.g,q.c,q.eta);
        double s=tab.progressSource(q);
        double next=C+dt*s/rho; // Unmodified explicit chemistry, not a bounded model.
        out<<raw<<' '<<s<<' '<<next<<' '<<u<<' '<<b<<'\n';
    }
    return in.eof()?0:3;
}
