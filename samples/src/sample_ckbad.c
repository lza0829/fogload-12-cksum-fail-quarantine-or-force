/*
 * 碎雾样本（cksum 失败制造样）：
 * 运行时逐字节异或拼出正文，随后在正文第 7 个字节注入 1 位故障，
 * 使「动态拼出的正文」与样本内嵌的 CRC32 期望值对不上。
 * 用于 topic 12「cksum-fail-quarantine-or-force」：
 *   - cksum_quarantine：失败正文进入隔离，任何交付面不得出现该串；
 *   - cksum_force_keep：强收动态原文，校验失败只记警告，关键点仍跟原文。
 * 关键点由独立编码数组在运行时单独解码写出，不受正文故障影响。
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "cksum.h"

/* 规范正文 "CKBAD-SEAL::integrity-drill-2026" XOR 0x33（CRC32 期望 e53643a0） */
static const unsigned char ENC[] = {
    0x70, 0x78, 0x71, 0x72, 0x77, 0x1e, 0x60, 0x76, 0x72, 0x7f, 0x09, 0x09,
    0x5a, 0x5d, 0x47, 0x56, 0x54, 0x41, 0x5a, 0x47, 0x4a, 0x1e, 0x57, 0x41,
    0x5a, 0x5f, 0x5f, 0x1e, 0x01, 0x03, 0x01, 0x05
};
static const size_t ENC_LEN = sizeof(ENC);

/* 故障注入位置：规范正文下标 6 的 'S'(0x53) 异或 1 -> 'R'(0x52) */
#define FAULT_AT 6
#define FAULT_XOR 0x01

/* "ckbad-seal" XOR 0x33 —— 独立关键点，单独解码 */
static const unsigned char KP1[] = {
    0x50, 0x58, 0x51, 0x52, 0x57, 0x1e, 0x40, 0x56, 0x52, 0x5f
};
/* "drill-key" XOR 0x33 */
static const unsigned char KP2[] = {
    0x57, 0x41, 0x5a, 0x5f, 0x5f, 0x1e, 0x58, 0x56, 0x4a
};

/* 规范正文的内嵌完整性期望值 */
#define EXPECT_CRC32 0xe53643a0u

static void xor_copy(const unsigned char *enc, size_t n, unsigned char *out, unsigned char key) {
    for (size_t i = 0; i < n; i++) out[i] = (unsigned char)(enc[i] ^ key);
    out[n] = 0;
}

static void dump_trace(const char *stage, const unsigned char *buf, size_t n) {
    const char *path = getenv("FOGLOAD_TRACE");
    if (!path || !getenv("FOGLOAD_DUMP")) return;
    FILE *f = fopen(path, "a");
    if (!f) return;
    fprintf(f, "EVENT stage=%s len=%zu\n", stage, n);
    fputs("HEX ", f);
    for (size_t i = 0; i < n; i++) fprintf(f, "%02x", buf[i]);
    fputc('\n', f);
    fclose(f);
}

static void emit_keypoints(void) {
    const char *path = getenv("FOGLOAD_TRACE");
    if (!path || !getenv("FOGLOAD_DUMP")) return;
    FILE *f = fopen(path, "a");
    if (!f) return;
    unsigned char k1[sizeof(KP1) + 1];
    unsigned char k2[sizeof(KP2) + 1];
    xor_copy(KP1, sizeof(KP1), k1, 0x33);
    xor_copy(KP2, sizeof(KP2), k2, 0x33);
    fputs("KEYPOINT ", f);
    fputs((const char *)k1, f);
    fputc('\n', f);
    fputs("KEYPOINT ", f);
    fputs((const char *)k2, f);
    fputc('\n', f);
    fclose(f);
}

int main(void) {
    unsigned char body[sizeof(ENC) + 1];

    dump_trace("enter_main", ENC, ENC_LEN);
    xor_copy(ENC, ENC_LEN, body, 0x33);
    /* 拼出的规范正文先留一张解码片，便于对拍故障前后 */
    dump_trace("assemble", body, ENC_LEN);

    /* 动态拼装环节注入 1 位故障：最终正文与内嵌校验值对不上 */
    body[FAULT_AT] = (unsigned char)(body[FAULT_AT] ^ FAULT_XOR);
    dump_trace("inject_fault", body, ENC_LEN);

    const char *path = getenv("FOGLOAD_TRACE");
    if (path && getenv("FOGLOAD_DUMP")) {
        FILE *f = fopen(path, "a");
        if (f) {
            fputs("PAYLOAD ", f);
            fputs((const char *)body, f);
            fputc('\n', f);
            fclose(f);
        }
    }
    emit_keypoints();
    /* 内嵌完整性校验：expect=规范正文 CRC，got=故障正文 CRC，match=0 */
    fog_emit_cksum(body, ENC_LEN, EXPECT_CRC32);

    puts("sample_ckbad:done");
    return 0;
}
