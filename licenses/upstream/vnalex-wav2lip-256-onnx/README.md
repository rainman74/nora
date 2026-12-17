---
license: other
tags:
  - onnx
  - wav2lip
  - lip-sync
  - lipsync
---

# wav2lip-256-onnx (mirror)

Cópia (mirror) do modelo Wav2Lip convertido para ONNX em resolução 256x256, usado para
geração de lip sync em tempo real / offline no navegador via ONNX Runtime Web.

Hospedado aqui apenas para viabilizar o carregamento direto via `fetch()` no navegador,
já que o repositório original distribui o arquivo apenas via GitHub Releases, que não
libera CORS para download programático a partir de páginas web.

## Origem

Modelo original: [instant-high/wav2lip-onnx-256](https://github.com/instant-high/wav2lip-onnx-256)
(repositório arquivado). Checkpoint 256x256 originalmente adaptado de
[Kedreamix/Linly-Talker](https://github.com/Kedreamix/Linly-Talker).

## Uso

Entradas do modelo:
- Espectrograma mel: tensor float32 `[1, 1, 80, 16]`
- Vídeo/rosto: tensor float32 `[1, 6, 256, 256]` (3 canais do rosto mascarado + 3 canais do rosto de referência, empilhados)

Saída: imagem RGB `256x256` com a região da boca reconstruída.

## Licença

Uso sujeito à licença do projeto original (Wav2Lip / wav2lip-onnx-256). Este repositório
apenas hospeda uma cópia do arquivo `.onnx` para fins de acessibilidade via CORS.
