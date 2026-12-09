/*
 * radiolack-drm: the compiled component of Radiolack's DRM decoder
 * (docs/design/later-milestones.md, section 6), a C library that Radiolack
 * loads through ctypes (src/radiolack/drmlib.py) from the radiolack-drm
 * package, one build per architecture serving every supported Python.
 *
 * It holds the Viterbi decoder alone, the one loop that NumPy cannot run
 * fast enough: DRM's convolutional code, of rate 1/4 and constraint length
 * 7 (ES 201 980, section 7.3.3), punctured. Everything else stays in NumPy
 * (src/radiolack/drm/).
 */

#include <stdlib.h>

/* The version of the functions below, as Radiolack calls them: raised at
   every change that an older Radiolack would call wrongly. */
#define RADIOLACK_DRM_ABI 2

#define STATES 64
#define OUTPUTS 4

int radiolack_drm_abi(void);
int radiolack_drm_viterbi(const float *metrics, int metric_count, const unsigned char *masks,
                          int steps, unsigned char *bits);

int radiolack_drm_abi(void)
{
    return RADIOLACK_DRM_ABI;
}

/* The generators of the mother code's four outputs, the current bit being
   the highest of the register's seven. */
static const unsigned char generators[OUTPUTS] = {0133, 0171, 0145, 0133};

static int parity(unsigned value)
{
    value ^= value >> 4;
    value ^= value >> 2;
    value ^= value >> 1;
    return (int) (value & 1u);
}

/* Decodes one block of the punctured code, which starts and ends in state
   zero, its last six bits being the tail.

   metrics: the soft values of the bits sent, in the order sent, positive
   for a bit 0 and the larger the surer. masks: for each of the steps, the
   mother code's outputs that it sent, bit j for output j, sent in the
   order of j. bits: the steps' decoded bits, the tail's included.

   Returns 0, -1 when the masks do not take exactly metric_count metrics or
   an argument is invalid, writing nothing then, or -2 when memory runs
   out. */
int radiolack_drm_viterbi(const float *metrics, int metric_count, const unsigned char *masks,
                          int steps, unsigned char *bits)
{
    unsigned char code[2 * STATES];
    float metric[STATES], next[STATES], branch[1 << OUTPUTS];
    unsigned char *decisions;
    long used = 0;

    if (metric_count < 0 || steps <= 0 || masks == NULL || bits == NULL
        || (metric_count > 0 && metrics == NULL))
        return -1;
    for (int step = 0; step < steps; step++) {
        if (masks[step] == 0 || masks[step] > 15)
            return -1;
        for (int output = 0; output < OUTPUTS; output++)
            used += (masks[step] >> output) & 1;
    }
    if (used != metric_count)
        return -1;
    decisions = malloc((size_t) steps * STATES);
    if (decisions == NULL)
        return -2;

    for (int reg = 0; reg < 2 * STATES; reg++) {
        code[reg] = 0;
        for (int output = 0; output < OUTPUTS; output++)
            code[reg] |= (unsigned char) (parity((unsigned) reg & generators[output]) << output);
    }
    for (int state = 0; state < STATES; state++)
        metric[state] = state == 0 ? 0.0f : -1e30f;

    const float *m = metrics;
    for (int step = 0; step < steps; step++) {
        unsigned mask = masks[step];
        /* The branch metric of each of the 16 output codes, over the outputs sent. */
        for (int value = 0; value < (1 << OUTPUTS); value++) {
            float sum = 0.0f;
            int taken = 0;
            for (int output = 0; output < OUTPUTS; output++) {
                if ((mask >> output) & 1u) {
                    float soft = m[taken++];
                    sum += ((value >> output) & 1) ? -soft : soft;
                }
            }
            branch[value] = sum;
        }
        for (int output = 0; output < OUTPUTS; output++)
            m += (mask >> output) & 1u;
        /* The register is (current bit << 6) | state, the next state its
           six highest bits: two registers reach each next state, differing
           in their oldest bit. */
        unsigned char *decided = decisions + (size_t) step * STATES;
        float best = -3e38f;
        for (int state = 0; state < STATES; state++) {
            int even = 2 * state, odd = 2 * state + 1;
            float from_even = metric[even & (STATES - 1)] + branch[code[even]];
            float from_odd = metric[odd & (STATES - 1)] + branch[code[odd]];
            int choose = from_odd > from_even;
            next[state] = choose ? from_odd : from_even;
            decided[state] = (unsigned char) choose;
            if (next[state] > best)
                best = next[state];
        }
        /* Kept near zero, so that a float's precision holds over long blocks. */
        for (int state = 0; state < STATES; state++)
            metric[state] = next[state] - best;
    }

    int state = 0;
    for (int step = steps - 1; step >= 0; step--) {
        int reg = 2 * state + decisions[(size_t) step * STATES + state];
        bits[step] = (unsigned char) (reg >> 6);
        state = reg & (STATES - 1);
    }
    free(decisions);
    return 0;
}
