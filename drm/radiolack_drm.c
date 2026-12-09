/*
 * radiolack-drm: the compiled component of Radiolack's DRM decoder
 * (docs/design/later-milestones.md, section 6), a C library that Radiolack
 * loads through ctypes (src/radiolack/drmlib.py) from the radiolack-drm
 * package, one build per architecture serving every supported Python.
 *
 * It will hold the Viterbi decoder alone. For now it holds what lets
 * Radiolack check that it loaded the library it expects: the interface's
 * version, which Radiolack compares with its own, and a self-test that
 * passes arrays both ways, as the decoder will.
 */

/* The version of the functions below, as Radiolack calls them: raised at
   every change that an older Radiolack would call wrongly. */
#define RADIOLACK_DRM_ABI 1

int radiolack_drm_abi(void);
int radiolack_drm_check(const double *input, double *output, int count);

int radiolack_drm_abi(void)
{
    return RADIOLACK_DRM_ABI;
}

/* Writes the input reversed and doubled into the output, which the caller
   compares with its own computation: arrays, their element type and their
   length reach the library as ctypes sends them. Returns 0, or -1 for a
   count below zero or a missing array, writing nothing then. */
int radiolack_drm_check(const double *input, double *output, int count)
{
    if (count < 0 || (count > 0 && (input == 0 || output == 0)))
        return -1;
    for (int index = 0; index < count; index++)
        output[index] = 2.0 * input[count - 1 - index];
    return 0;
}
