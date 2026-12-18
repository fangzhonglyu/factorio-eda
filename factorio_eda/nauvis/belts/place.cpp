// Anneal a packing of variable-width banks. Coordinates are derived from
// the ordered shelves, so all proposals are overlap-free by construction.
#include <algorithm>
#include <cmath>
#include <iostream>
#include <iomanip>
#include <limits>
#include <numeric>
#include <random>
#include <string>
#include <tuple>
#include <vector>

using namespace std;
struct Bank { int w,lo,hi,wet,extra; };
struct Edge { int u,v,src,dst,weight; };
struct Hotspot { int x,y,pitch; double weight; };
struct Site { int x,y,flip; };
struct Shelf { vector<int> ids; int bias=0; };
struct State { vector<Shelf> shelves; vector<int> flip; };
struct Layout {
    int west,width,bottom,hpad,vpad,inset; double balance;
    int height,refinery,external,dx=0,dy=0;
    vector<Hotspot> hotspots;
    vector<Bank> bank;
    vector<Edge> edges;
    vector<Site> pose;
    vector<int> side;
    double evaluate(const State& state) {
        const int n=bank.size();
        int floor=bottom;
        double cost=0;
        int index=0;
        for (const Shelf& r : state.shelves) {
            bool bay=index++>=int(state.shelves.size())-inset;
            int offset=bay?35+hpad:0;
            int w=offset,h=bay?10:0;
            if(r.ids.empty()&&bay){cost+=1000;floor-=10+vpad;continue;}
            for (int i:r.ids) {
                const auto& b=bank[i];
                if (b.wet && w!=0) return 1e10;
                w+=b.w+b.extra+hpad;
                h=max(h,b.hi-b.lo+1);
            }
            if (!w) continue;
            w-=hpad;
            if (w>width) cost+=150*(w-width);
            int slack=max(0,width-w);
            cost+=balance*.015*slack*slack*h;
            int x=west+offset;
            if(!bank[r.ids.front()].wet) x+=r.bias*slack/4;
            for (int i:r.ids) {
                const auto& b=bank[i];
                int flip=state.flip[i];
                int top=flip==1?b.lo:-b.hi;
                pose[i]={x+b.extra/2,floor-h+1-top,flip};
                // Penalize empty corners of the taller shelves.
                cost+=(h-b.hi+b.lo-1)*(b.w+b.extra)*0.17;
                x+=b.w+b.extra+hpad;
            }
            floor-=h+vpad;
        }
        cost+=16*(bottom-floor);
        if(height || !hotspots.empty()){
            // The window is often much larger than the packed shelves.
            // Center the entire production envelope before pricing the
            // connections to fixed mines, macros and interface pins.
            int left=refinery?west:west+width, right=west+refinery;
            int top=bottom+1, south=external?bottom+31:floor;
            for(int i=0;i<n;i++){
                const auto& b=bank[i];
                const auto& p=pose[i];
                int y=p.y+(p.flip==1?b.lo:-b.hi);
                left=min(left,p.x-b.extra/2);
                right=max(right,p.x+b.w+b.extra/2);
                top=min(top,y);
                south=max(south,y+b.hi-b.lo);
            }
            if(height){
                dx=west+width/2-left-(right-left)/2;
                dy=bottom+31*external-(height-1)/2-top-(south-top+1)/2;
                // Never shift an oversized stack past the surveyed south edge.
                dy=min(dy,bottom+31*external-south);
                cost+=150*max(0,south-top+1-height);
            }
            for(int i=0;i<n;i++){
                const auto& b=bank[i];
                auto& p=pose[i];
                p.x+=dx; p.y+=dy;
                int y=p.y+(p.flip==1?b.lo:-b.hi);
                // Preserve open routing tracks where the first pass saw
                // competing paths. Include one terminal column on each side.
                for(const auto& h:hotspots){
                    int w=min(p.x+b.w+1,h.x+h.pitch)-max(p.x-1,h.x);
                    int a=min(y+b.hi-b.lo+1,h.y+h.pitch)-max(y,h.y);
                    if(w>0 && a>0)cost+=w*a*h.weight;
                }
            }
        }
        // Try both actual output ends against each destination's legal
        // input pins. A north/south feeder coming off a mineral patch has
        // fixed x. Wet plants always face the routing fabric to their east.
        fill(side.begin(),side.end(),0);
        for (auto& e:edges) {
            int a=e.u,b=e.v;
            if(a>=n)continue;
            int u=pose[b].x;
            int dx=pose[a].x, ex=dx+bank[a].w;
            const auto cost_to=[&](int x){
                if(b>=n)return abs(x-u);
                int right=abs(x-u-bank[b].w);
                if(bank[b].wet)return right;
                return min(abs(x-u+1),right);
            };
            side[a]+=cost_to(dx-1)-cost_to(ex);
        }
        for(const Edge& e:edges){
            int a=e.u,b=e.v;
            int x=pose[a].x,y=pose[a].y+pose[a].flip*e.src;
            int u=pose[b].x,v=pose[b].y+pose[b].flip*e.dst;
            int out=(a>=n?0:(bank[a].wet||side[a]>=0?1:-1));
            x+=out==1?bank[a].w:out;
            int in=(b>=n?0:(!bank[b].wet&&2*x<2*u+bank[b].w?1:-1));
            u+=in==1?-1:(in==-1?bank[b].w:0);
            int dx=abs(x-u),dy=abs(y-v);
            int detour=out*(u-x)<0?min(dx*2,12):0;
            detour+=in*(u-x)<0?min(dx*2,12):0;
            cost+=(dx+1.3*dy+detour)*(1.0+.3*min(e.weight,1500)/1500.);
        }
        return cost;
    }
};
int main(int argc, char** argv){
    const bool trace=argc==2 && string(argv[1])=="--trace";
    int n,anchors,edges,seed,iterations,hotspots;
    Layout l;
    if(!(cin>>n>>anchors>>edges>>l.west>>l.width>>l.bottom>>l.hpad>>l.vpad>>l.inset>>l.balance>>seed>>iterations))return 1;
    if(!(cin>>l.height>>l.refinery>>l.external>>hotspots))return 1;
    l.hotspots.resize(hotspots);
    for(auto& h:l.hotspots)cin>>h.x>>h.y>>h.pitch>>h.weight;
    l.bank.resize(n);l.pose.resize(n+anchors);l.side.resize(n);
    l.edges.resize(edges);
    for(auto& b:l.bank)cin>>b.w>>b.lo>>b.hi>>b.wet>>b.extra;
    for(int i=n;i<n+anchors;i++){cin>>l.pose[i].x>>l.pose[i].y;l.pose[i].flip=1;}
    for(auto& e:l.edges)cin>>e.u>>e.v>>e.src>>e.dst>>e.weight;
    if(!cin)return 2;
    mt19937 rng(seed);
    auto rnd=[&](int m){return int(rng()%m);};
    State state;state.flip.assign(n,1);
    vector<int> dry;
    for(int i=0;i<n;i++)if(l.bank[i].wet)state.shelves.push_back({{i}});else dry.push_back(i);
    shuffle(dry.begin(),dry.end(),rng);
    stable_sort(dry.begin(),dry.end(),[&](int a,int b){return l.bank[a].w>l.bank[b].w;});
    for(int i:dry){
        bool ok=false;
        for(auto& shelf:state.shelves){
            int w=l.bank[i].w+l.bank[i].extra;
            for(int j:shelf.ids)w+=l.bank[j].w+l.bank[j].extra+l.hpad;
            if(w<=l.width){shelf.ids.push_back(i);ok=true;break;}
        }
        if(!ok)state.shelves.push_back({{i}});
    }
    state.shelves.push_back({});
    if(l.inset){
        while(int(state.shelves.size())<l.inset+n-int(dry.size())+1)state.shelves.push_back({});
        state.shelves.push_back({});
    }
    double current=l.evaluate(state),best=current;
    auto result=l.pose;
    int dx=l.dx,dy=l.dy;
    // Prefix optional incumbent updates, leaving the final site records unchanged.
    const auto record=[&](int step) {
        if(!trace)return;
        cout<<"# "<<step<<" "<<setprecision(15)<<best;
        for(int i=0;i<n;i++)cout<<" "<<result[i].x<<" "<<result[i].y<<" "<<result[i].flip;
        cout<<endl;
    };
    record(0);
    const int m=state.shelves.size();
    // Sample the actual walk on a uniform proposal clock. Incumbents alone
    // hide long flat stretches, and one shelf move can relocate many banks.
    const int interval=1000, patience=12;
    vector<double> history;
    int accepted=0, proposed=0;
    for(int it=0;it<=iterations;it++){
        const double temp=130*exp(-6.5*it/max(1,iterations));
        if(it%interval==0 || it==iterations){
            history.push_back(best);
            const bool stable=temp<1 && history.size()>patience
                && history[history.size()-1-patience]-best <= best*0.001
                && current-best <= best*0.001;
            if(trace)cout<<"@ "<<it<<" "<<setprecision(15)<<best<<" "<<current
                          <<" "<<temp<<" "<<accepted<<" "<<proposed<<" "
                          <<(it==iterations?"budget":stable?"plateau":"search")<<endl;
            if(stable || it==iterations)break;
            accepted=proposed=0;
        }
        int a=rnd(m),b=rnd(m),op=rnd(100);
        auto& sa=state.shelves[a];auto& sb=state.shelves[b];
        if(sa.ids.empty())continue;
        int i=rnd(sa.ids.size()),k=sa.ids[i];
        int j=sb.ids.empty()?0:rnd(sb.ids.size());
        int saved=sa.bias;
        if(op<31){
            if(sb.ids.empty())continue;
            swap(sa.ids[i],sb.ids[j]);
        }else if(op<62){
            sa.ids.erase(sa.ids.begin()+i);
            j=rnd(sb.ids.size()+1);
            sb.ids.insert(sb.ids.begin()+j,k);
        }else if(op<73){
            swap(sa,sb);
        }else if(op<89){
            if(l.bank[k].wet)continue;
            state.flip[k]*=-1;
        }else sa.bias=rnd(5);
        double c=l.evaluate(state);
        proposed++;
        if(c<current || rng() < exp((current-c)/temp)*rng.max()){
            accepted++;
            current=c;
            if(c<best){best=c;result=l.pose;dx=l.dx;dy=l.dy;record(it+1);}
        }else if(op<31)swap(sa.ids[i],sb.ids[j]);
        else if(op<62){sb.ids.erase(sb.ids.begin()+j);sa.ids.insert(sa.ids.begin()+i,k);}
        else if(op<73)swap(sa,sb);
        else if(op<89)state.flip[k]*=-1;
        else sa.bias=saved;
    }
    if(l.height)cout<<"! "<<dx<<" "<<dy<<"\n";
    for(int i=0;i<n;i++)cout<<result[i].x<<" "<<result[i].y<<" "<<result[i].flip<<"\n";
}
