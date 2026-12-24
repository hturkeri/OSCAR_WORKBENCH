// Compressed incidence. Fill faces in ascending order for reproducible serial updates.
struct Incidence {
    vector<int> offset,items,position;
    explicit Incidence(int n):offset(n+1){}
    void count(int i){++offset[i+1];}
    void prepare(){
        for(size_t k=1;k<offset.size();k++)offset[k]+=offset[k-1];
        items.resize(offset.back());position=offset;
    }
    void add(int i,int face){items[position[i]++]=face;}
    void finish(){vector<int>().swap(position);}
    struct Slice{
        const int *a,*b;
        const int* begin()const{return a;}
        const int* end()const{return b;}
        size_t size()const{return b-a;}
    };
    Slice operator[](int i)const{return {items.data()+offset[i],items.data()+offset[i+1]};}
};
