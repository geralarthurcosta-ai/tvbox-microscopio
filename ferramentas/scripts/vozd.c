/*
 * vozd — serviço de transcrição da estação de microscópio (whisper.cpp como biblioteca).
 *
 * Carrega o modelo UMA vez e atende pedidos pela entrada padrão, uma linha por pedido:
 *     <arquivo.wav> <max_tokens> <janela>      (janela 0 = automática pelo tamanho da fala)
 * Responde uma linha na saída padrão com o texto (e o tempo gasto vai para a saída de erro).
 *
 * Por que não o whisper-cli: com falas curtas o modelo enche o silêncio repetindo a última
 * palavra ("zoom zoom zoom..."), e a linha de comando não tem teto de palavras. Aqui usamos
 * max_tokens (o laço para sozinho), decodificação simples (greedy, 10x mais rápida que o feixe),
 * sem novas tentativas, sem contexto anterior e com o modelo já na memória.
 *
 * WAV esperado: PCM 16 bits, mono, 16 kHz (o que o btrc.py gera).
 * Uso: vozd <modelo.bin> [arquivo_com_prompt]
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <time.h>
#include "whisper.h"

static float *le_wav(const char *nome, int *n)
{
    FILE *f = fopen(nome, "rb");
    if (!f) return NULL;
    char id[4]; uint32_t tam;
    if (fread(id, 1, 4, f) != 4 || memcmp(id, "RIFF", 4)) { fclose(f); return NULL; }
    fseek(f, 12, SEEK_SET);
    while (fread(id, 1, 4, f) == 4 && fread(&tam, 4, 1, f) == 1) {
        if (!memcmp(id, "data", 4)) {
            int amostras = (int)(tam / 2);
            int16_t *b = malloc(tam);
            float *x = malloc(sizeof(float) * (amostras + 16000));   /* folga para enchimento */
            if (!b || !x || fread(b, 2, amostras, f) != (size_t)amostras) { free(b); free(x); fclose(f); return NULL; }
            for (int i = 0; i < amostras; i++) x[i] = b[i] / 32768.0f;
            free(b); fclose(f); *n = amostras; return x;
        }
        fseek(f, tam + (tam & 1), SEEK_CUR);
    }
    fclose(f);
    return NULL;
}

static double agora(void)
{
    struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec / 1e9;
}

int main(int argc, char **argv)
{
    if (argc < 2) { fprintf(stderr, "uso: vozd <modelo.bin> [prompt.txt]\n"); return 2; }
    static char prompt[1024] = "";
    if (argc > 2) {
        FILE *p = fopen(argv[2], "r");
        if (p) { size_t k = fread(prompt, 1, sizeof(prompt) - 1, p); prompt[k] = 0; fclose(p); }
        char *nl = strchr(prompt, '\n'); if (nl) *nl = 0;
    }
    struct whisper_context_params cp = whisper_context_default_params();
    struct whisper_context *ctx = whisper_init_from_file_with_params(argv[1], cp);
    if (!ctx) { fprintf(stderr, "vozd: não consegui carregar %s\n", argv[1]); return 1; }
    printf("pronto\n"); fflush(stdout);

    char linha[1024];
    while (fgets(linha, sizeof linha, stdin)) {
        char wav[900]; int max_tok = 32, janela = 0;
        if (sscanf(linha, "%899s %d %d", wav, &max_tok, &janela) < 1) continue;
        int n = 0;
        float *x = le_wav(wav, &n);
        if (!x) { printf("\n"); fflush(stdout); fprintf(stderr, "vozd: wav inválido %s\n", wav); continue; }
        /* Fala muito curta: completa com silêncio até 1 s (o modelo erra menos) */
        if (n < 16000) { memset(x + n, 0, sizeof(float) * (16000 - n)); n = 16000; }
        if (janela <= 0) {
            janela = (int)(n / 16000.0 * 50) + 32;          /* 50 posições por segundo + folga */
            if (janela > 1500) janela = 1500;
        }
        struct whisper_full_params p = whisper_full_default_params(WHISPER_SAMPLING_GREEDY);
        p.n_threads = 4;
        p.language = "pt";
        p.no_context = true;
        p.no_timestamps = true;
        p.single_segment = true;
        p.print_progress = p.print_realtime = p.print_special = p.print_timestamps = false;
        p.max_tokens = max_tok;
        p.audio_ctx = janela;
        p.suppress_nst = true;
        p.temperature = 0.0f;
        p.temperature_inc = 0.0f;                           /* sem novas tentativas */
        p.greedy.best_of = 1;
        if (prompt[0]) p.initial_prompt = prompt;
        double t0 = agora();
        int r = whisper_full(ctx, p, x, n);
        free(x);
        char saida[4096] = "";
        if (r == 0) {
            int ns = whisper_full_n_segments(ctx);
            for (int i = 0; i < ns; i++) {
                strncat(saida, whisper_full_get_segment_text(ctx, i), sizeof(saida) - strlen(saida) - 1);
            }
        }
        for (char *c = saida; *c; c++) if (*c == '\n' || *c == '\r') *c = ' ';
        printf("%s\n", saida); fflush(stdout);
        fprintf(stderr, "vozd: %.1f s de fala, janela %d, %.2f s para transcrever\n", n / 16000.0, janela, agora() - t0);
    }
    whisper_free(ctx);
    return 0;
}
