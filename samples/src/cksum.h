/*
 * 雾载样本共用：内嵌完整性校验（CRC32/IEEE，与 Python zlib.crc32 同参数）。
 * 样本在动态拼出正文后，把「内嵌期望校验值」与「实算校验值」写成 CKSUM 迹行，
 * 引擎据此判断正文是否过得了内嵌完整性校验。
 */
#ifndef FOGLOAD_CKSUM_H
#define FOGLOAD_CKSUM_H

#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <stddef.h>

static uint32_t fog_crc32(const unsigned char *data, size_t n) {
    uint32_t crc = 0xffffffffu;
    for (size_t i = 0; i < n; i++) {
        crc ^= (uint32_t)data[i];
        for (int b = 0; b < 8; b++) {
            if (crc & 1u) {
                crc = (crc >> 1) ^ 0xedb88320u;
            } else {
                crc >>= 1;
            }
        }
    }
    return crc ^ 0xffffffffu;
}

/*
 * 追加一行：
 *   CKSUM algo=crc32 expect=<期望> got=<实算> match=<1|0>
 * 只有 FOGLOAD_DUMP=1 且 FOGLOAD_TRACE 指向迹文件时才写出。
 */
static void fog_emit_cksum(const unsigned char *body, size_t n, uint32_t expect_crc) {
    const char *path = getenv("FOGLOAD_TRACE");
    if (!path || !getenv("FOGLOAD_DUMP")) return;
    uint32_t got = fog_crc32(body, n);
    FILE *f = fopen(path, "a");
    if (!f) return;
    fprintf(f,
            "CKSUM algo=crc32 expect=%08x got=%08x match=%d\n",
            (unsigned int)expect_crc,
            (unsigned int)got,
            (got == expect_crc) ? 1 : 0);
    fclose(f);
}

#endif /* FOGLOAD_CKSUM_H */
