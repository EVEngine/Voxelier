#include "voxelier/surface.hpp"
#include <algorithm>
#include <sstream>
#include <string>
int main()
{
    std::istringstream input("size 33 1 1\ncolor 255 aabbcc\nbox 31 0 0 32 0 0 255\n");
    std::ostringstream out;
    voxelier::write_surface(voxelier::compile(input), out);
    std::istringstream obj(out.str());
    int faces = 0, vertices = 0;
    double maxx = 0;
    std::string op;
    while (obj >> op)
    {
        if (op == "v")
        {
            double x, y, z;
            if (!(obj >> x >> y >> z))
                return 1;
            maxx = std::max(maxx, x);
            ++vertices;
        }
        else if (op == "f")
        {
            int a, b, c, d;
            if (!(obj >> a >> b >> c >> d) || a != vertices - 3 || b != vertices || c != vertices - 1 ||
                d != vertices - 2)
                return 1;
            ++faces;
        }
        else
            return 1;
    }
    return faces == 10 && vertices == 40 && maxx == 33 ? 0 : 1;
}
