#include "yl_capacity.h"
int main(void)
{
    return !(yl_fits(25728, 20480, 17848) && yl_fits(57008, 20480, 65536) &&
             !yl_fits(57012, 20480, 1) && !yl_fits(25728, 20484, 1) &&
             !yl_fits(25728, 20480, 65537) && !yl_fits(UINT32_MAX, 4, 1) &&
             !yl_fits(32, UINT32_MAX, 1) && !yl_fits(32, 0, 1) &&
             !yl_fits(33, 4, 1) && !yl_fits(32, 4, 0));
}
