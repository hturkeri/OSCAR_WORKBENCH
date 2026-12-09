// pm_facelist.hpp - face lists of the polyhedral mesh as one flat array (CSR): the vertex lists of all faces one
// after another in 'nodes', face f is nodes[start[f] .. start[f + 1]).  Replaces std::vector<std::vector<int>> (24
// bytes of vector header + one heap block per face, ~61 bytes per face measured) by 4 bytes per face + 4 per vertex.
// Same contents and order as the list of lists it replaces: every loop sees the same sequence.
//
// Access: faces[f] is a view (FaceView: const; FaceRef: the entries can be changed in place, not the size).  The
// size of a face cannot change in place: steps that change the topology build a new list (push_back / append in face
// order) - the builder is the list itself.  A view stays valid until the list grows (push_back / append / reserve)
// or is cleared: never keep a view of a list while appending to the same list.
//
// Vertex indices and face sizes are int (as before: points, faces and cells stay below 2^31); the face offsets
// (start) are 64-bit (v33.3): the total vertex count of one list may exceed 2^31 (80+ million polyhedral cells at
// ~27 face vertices per cell).  Memory: 8 instead of 4 bytes per face (~+5 % of the list).
#ifndef PM_FACELIST_HPP
#define PM_FACELIST_HPP

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <iterator>
#include <stdexcept>
#include <vector>

// read-only view of one face (also of any std::vector<int>)
struct FaceView
{
    const int* p_ = nullptr;
    int n_ = 0;
    FaceView() = default;
    FaceView(const int* p, int n) : p_(p), n_(n) {}
    FaceView(const std::vector<int>& v) : p_(v.data()), n_(int(v.size())) {}
    const int* begin() const { return p_; }
    const int* end() const { return p_ + n_; }
    const int* data() const { return p_; }
    size_t size() const { return size_t(n_); }
    bool empty() const { return n_ == 0; }
    int operator[](size_t k) const { return p_[k]; }
    int front() const { return p_[0]; }
    int back() const { return p_[n_ - 1]; }
    std::reverse_iterator<const int*> rbegin() const { return std::reverse_iterator<const int*>(end()); }
    std::reverse_iterator<const int*> rend() const { return std::reverse_iterator<const int*>(begin()); }
    std::vector<int> vec() const { return std::vector<int>(p_, p_ + n_); }
    operator std::vector<int>() const { return vec(); }
    bool operator==(const FaceView& o) const { return n_ == o.n_ && std::equal(p_, p_ + n_, o.p_); }
    bool operator!=(const FaceView& o) const { return !(*this == o); }
};
// view of one face whose entries may be changed in place (renumbering, reversal); the size is fixed
struct FaceRef
{
    int* p_ = nullptr;
    int n_ = 0;
    FaceRef(int* p, int n) : p_(p), n_(n) {}
    int* begin() const { return p_; }
    int* end() const { return p_ + n_; }
    int* data() const { return p_; }
    size_t size() const { return size_t(n_); }
    bool empty() const { return n_ == 0; }
    int& operator[](size_t k) const { return p_[k]; }
    int& front() const { return p_[0]; }
    int& back() const { return p_[n_ - 1]; }
    std::vector<int> vec() const { return std::vector<int>(p_, p_ + n_); }
    operator std::vector<int>() const { return vec(); }
    operator FaceView() const { return FaceView(p_, n_); }
    // copies a face of the same size into this one (the size of a face cannot change in place)
    const FaceRef& operator=(FaceView v) const
    {
        if (int(v.size()) != n_) throw std::logic_error("FaceRef: a face cannot change its size in place");
        std::copy(v.begin(), v.end(), p_);
        return *this;
    }
};

class FaceList
{
    std::vector<int64_t> start_{0}; // nFaces + 1 entries (64-bit offsets, v33.3)
    std::vector<int> nodes_;

    void grow(size_t n) { start_.push_back(int64_t(nodes_.size() + n)); }

public:
    FaceList() = default;
    size_t size() const { return start_.size() - 1; }
    bool empty() const { return start_.size() == 1; }
    FaceView operator[](size_t f) const { return FaceView(nodes_.data() + start_[f], int(start_[f + 1] - start_[f])); }
    FaceRef operator[](size_t f) { return FaceRef(nodes_.data() + start_[f], int(start_[f + 1] - start_[f])); }
    int faceSize(size_t f) const { return int(start_[f + 1] - start_[f]); }
    // total number of face vertices
    size_t nodeCount() const { return nodes_.size(); }
    // raw CSR arrays (writers, adjacency builders)
    const std::vector<int64_t>& starts() const { return start_; }
    const std::vector<int>& nodes() const { return nodes_; }

    void reserve(size_t nFaces, size_t nNodes = 0)
    {
        start_.reserve(nFaces + 1);
        if (nNodes) nodes_.reserve(nNodes);
    }
    // appends a face (a copy of the given vertex list)
    void push_back(FaceView v)
    {
        grow(v.size());
        nodes_.insert(nodes_.end(), v.begin(), v.end());
    }
    // appends a face of n entries and returns them for filling (valid until the list grows)
    FaceRef append(int n)
    {
        grow(size_t(n));
        nodes_.resize(nodes_.size() + size_t(n));
        return (*this)[size() - 1];
    }
    void clear()
    {
        start_.assign(1, 0);
        nodes_.clear();
    }
    // frees the storage
    void release() { FaceList().swap(*this); }
    void shrink_to_fit() { start_.shrink_to_fit(), nodes_.shrink_to_fit(); }
    void swap(FaceList& o) { start_.swap(o.start_), nodes_.swap(o.nodes_); }
    // moves the CSR arrays out (the list is empty afterwards) / takes them over (lending without a copy)
    void take(std::vector<int64_t>& start, std::vector<int>& nodes)
    {
        start.swap(start_), nodes.swap(nodes_);
        clear();
    }
    void give(std::vector<int64_t>& start, std::vector<int>& nodes)
    {
        if (start.empty() || start.back() < 0 || size_t(start.back()) != nodes.size()) throw std::logic_error("FaceList::give: not a CSR face list");
        start_.swap(start), nodes_.swap(nodes);
        start.clear(), nodes.clear();
    }
    // 32-bit row starts (tools / tests that build small lists): converted, the nodes move over
    void give(std::vector<int>& start, std::vector<int>& nodes)
    {
        std::vector<int64_t> s(start.begin(), start.end());
        give(s, nodes);
        start.clear();
    }
    // faces first .. first + rows.size() - 1 replaced by the given lists (sizes may differ: then the list is rebuilt)
    void replaceRange(size_t first, const std::vector<std::vector<int>>& rows)
    {
        bool same = true;
        for (size_t i = 0; i < rows.size() && same; ++i) same = rows[i].size() == size_t(faceSize(first + i));
        if (same)
        {
            for (size_t i = 0; i < rows.size(); ++i) std::copy(rows[i].begin(), rows[i].end(), nodes_.begin() + start_[first + i]);
            return;
        }
        FaceList o;
        size_t nn = nodes_.size() - size_t(start_[first + rows.size()] - start_[first]);
        for (auto& r : rows) nn += r.size();
        o.reserve(size(), nn);
        for (size_t f = 0; f < size(); ++f)
            if (f >= first && f < first + rows.size()) o.push_back(rows[f - first]);
            else o.push_back((*this)[f]);
        swap(o);
    }
    bool operator==(const FaceList& o) const { return start_ == o.start_ && nodes_ == o.nodes_; }
    bool operator!=(const FaceList& o) const { return !(*this == o); }

    struct const_iterator
    {
        const FaceList* L;
        size_t f;
        FaceView operator*() const { return (*L)[f]; }
        const_iterator& operator++() { return ++f, *this; }
        bool operator!=(const const_iterator& o) const { return f != o.f; }
        bool operator==(const const_iterator& o) const { return f == o.f; }
    };
    const_iterator begin() const { return {this, 0}; }
    const_iterator end() const { return {this, size()}; }
};

#endif
