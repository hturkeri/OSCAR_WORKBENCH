// SPDX-License-Identifier: GPL-3.0-or-later
#include "FGMTable.H"
#include <fstream>
#include <iomanip>
int main(int argc,char** argv)
{
    if(argc!=4)return 2;
    Foam::FGMTable table(argv[1]);
    std::ifstream input(argv[2]);std::ofstream output(argv[3]);
    if(!input || !output)return 3;
    output<<std::setprecision(17);
    double z,v,C,h;
    while(input>>z>>v>>C>>h)
    {
        auto q=table.coordinates(z,v,C,h);
        output<<q.z<<' '<<q.g<<' '<<q.c<<' '<<q.eta;
        for(Foam::label f=0;f<table.names().size();++f)
            output<<' '<<table.lookup(f,q.z,q.g,q.c,q.eta);
        output<<'\n';
    }
    return input.eof()?0:4;
}
