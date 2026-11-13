# Voice Studio

Estúdio de voz para Windows que roda no seu computador: clona uma voz a partir de alguns segundos de áudio, cria vozes por descrição, monta diálogos com vários personagens e transcreve áudio. Depois de instalado, não depende de internet nem de conta em serviço nenhum.

<p align="center"><img src="assets/logo.png" width="96" alt="Logo do Voice Studio"></p>

## O que faz

| Aba | Para quê |
|---|---|
| **Clone de Voz** | Gera fala com a voz de um áudio de amostra de 5 a 10 segundos. |
| **Texto para Voz** | Cria uma voz por descrição (gênero, idade, tom, estilo) e narra o texto. |
| **Diálogo de Várias Vozes** | Lê um roteiro no formato `<Nome> fala` e usa uma voz por personagem. |
| **Voz para Texto** | Transcreve áudio ou vídeo, com exportação em TXT ou SRT. |
| **Webhook** | API HTTP local para gerar voz e transcrever a partir de outros programas. |

Em todas as abas de geração o texto vira uma tabela, uma frase por linha. Cada linha pode ser ouvida, regerada ou salva separadamente.

Outros recursos:

- **Conferência de palavras.** Cada linha gerada é transcrita e comparada com o texto; se as palavras não baterem, o app gera de novo e fica com a melhor tentativa.
- **Números por extenso.** `R$ 1.250,50`, `37,5%`, `14h30` e `1º` são convertidos em palavras antes da geração.
- **Dicionário de pronúncia** por idioma, para siglas e nomes.
- **Biblioteca de vozes** com backup e restauração; vem com 16 vozes de exemplo.
- **Masterização** com seis predefinições e exportação em WAV, MP3 ou FLAC, com legenda `.srt`.
- **646 idiomas** para geração.

## Requisitos

- Windows 10 ou 11
- Python 3.10, 3.11 ou 3.12
- Placa NVIDIA com 6 GB de VRAM ou mais (8 GB recomendado). Sem ela o app funciona pela CPU, bem mais devagar.
- Cerca de 15 GB livres em disco

## Instalação

1. Baixe ou clone este repositório.
2. Dê dois cliques em `instalar.bat`.
3. Abra pelo atalho **Voice Studio** criado na Área de Trabalho.

O instalador cria um ambiente isolado em `.venv`, instala o PyTorch (com GPU quando houver placa NVIDIA) e as bibliotecas, baixa os dois modelos de IA (cerca de 5 GB) e cria o atalho. Leva de 15 a 40 minutos conforme a internet. Se for interrompido, rode de novo: ele continua de onde parou.

Para abrir sem o atalho, use `run.bat`.

## Uso

Ao abrir, o app carrega os modelos sozinho. Quando a barra lateral mostrar **Modelo pronto**, é só gerar:

1. Em **Clone de Voz**, selecione o áudio de amostra, clique em **Sugerir com IA** para transcrevê-lo e confirme que você tem autorização para usar aquela voz.
2. Digite o texto, clique em **Adicionar à tabela** e depois em **Iniciar processamento**.
3. Ouça pelo player, ajuste o que precisar e exporte em **Configurações de exportação**.

Para reutilizar a voz depois, salve-a em **Biblioteca de Vozes**.

**Modelo em espera** não é erro: o app tira o modelo da memória quando fica ocioso e recarrega sozinho na próxima geração. O tempo de espera é configurável em **Configuração do Ambiente**.

## Webhook

Ligue o servidor na página **Webhook**. Ele escuta em `http://127.0.0.1:8765` e exige a chave mostrada na tela, no cabeçalho `X-API-Key`.

| Rota | O que faz |
|---|---|
| `GET /ping` | Estado do app. Não exige chave. |
| `GET /voices` | Lista as vozes da biblioteca. |
| `POST /tts` | Texto para áudio. |
| `POST /transcribe` | Áudio para texto. |

```bash
curl -X POST http://127.0.0.1:8765/tts \
  -H "X-API-Key: SUA_CHAVE" \
  -H "Content-Type: application/json" \
  -d '{"text": "Olá! Este áudio veio pela API.", "language": "pt", "voice": "Helena", "format": "mp3"}' \
  --output fala.mp3
```

Campos de `/tts`: `text` (obrigatório), `voice` (nome ou id da biblioteca), `language`, `speed`, `steps`, `format` (`wav`, `mp3`, `flac`), `preset` (`raw`, `broadcast`, `podcast`, `cinema`, `warm`, `bright`), `verify` e `output` (`audio` devolve o arquivo; `file` salva na pasta de saída e devolve o caminho). Sem `voice`, use `instruct` para descrever a voz ou `ref_audio` e `ref_text` para clonar de um arquivo.

Por padrão só programas no mesmo computador alcançam a API. O acesso pela rede é uma opção na própria página; quem tiver a chave consegue gerar áudio na sua máquina.

## Estrutura

```
main.py              entrada do aplicativo
instalar.bat / .py   instalador
run.bat              abre o app sem o atalho
voicestudio/
  ui.py              janela principal, abas e página do Webhook
  script.py          tabela de roteiro, geração e exportação
  widgets.py         tema e componentes (player, forma de onda, seções)
  engine.py          geração de voz, conferência de palavras e transcrição
  speak.py           números por extenso, dicionário de pronúncia, fidelidade
  text.py            divisão do texto em linhas e leitura de .srt
  dialogue.py        leitura do roteiro de diálogo
  voicebank.py       biblioteca de vozes (JSON + WAV, sem pickle)
  audio.py           leitura, masterização e exportação de áudio
  api.py             servidor do Webhook
  models.py          verificação e download dos modelos
  factory.py         pacote de vozes de exemplo
assets/              logo e pacote de vozes de exemplo
tests/               testes da lógica que não depende de GPU
```

Os dados de cada instalação ficam fora do repositório: `data/` (vozes, configuração, dicionário de pronúncia e log) e `output/` (áudios exportados).

## Desenvolvimento

```bash
.venv\Scripts\python -m pip install pytest
.venv\Scripts\python -m pytest tests
```

Os testes cobrem divisão de texto, números por extenso, conferência de palavras, roteiro de diálogo, áudio e biblioteca de vozes. A geração de voz em si precisa da GPU e dos modelos, e não entra nos testes automáticos.

Para refazer os ícones a partir de `assets/logo.svg`: `python assets/build_icons.py` (precisa do Pillow).

## Modelos usados

- Voz: [OmniVoice](https://github.com/k2-fsa/OmniVoice), da k2-fsa (código sob Apache-2.0)
- Transcrição: [Whisper large-v3-turbo](https://huggingface.co/openai/whisper-large-v3-turbo), da OpenAI

As vozes de exemplo são sintéticas, criadas por este app a partir de descrições.

## Uso responsável

Clone apenas a sua própria voz ou a de quem autorizou. Não use o app para se passar por outra pessoa nem para enganar alguém.
