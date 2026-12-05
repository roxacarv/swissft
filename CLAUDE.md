# CLAUDE.md

App desktop em Python chamado **Swissft** (antes "ronop"; o repositório e as pastas ainda usam esse nome) para edição simples de vídeo e PDF. A interface é **CustomTkinter 6** e o trabalho pesado é feito chamando os binários **ffmpeg/ffprobe** (vídeo) e **PyMuPDF** (`fitz`, PDF). Todo o texto da interface é em **português do Brasil**: mantenha assim.

## Rodar

```bash
cd ronop
python3 -m venv venv && venv/bin/pip install -r requirements.txt   # só na primeira vez
venv/bin/python swissft.py
```

No PATH do usuário: `~/.local/bin/swissft` (script que roda o `swissft.py` com o Python do venv) e `~/.local/bin/ronop`, um symlink para ele mantido como alias. Esses arquivos ficam fora do repositório; se mover a pasta do projeto, atualize o caminho dentro do `swissft`.

Precisa de `ffmpeg` e `ffprobe` no PATH (`sudo apt install ffmpeg`) e do Tk do sistema (`python3-tk`). O código usa `-display_rotation`, que exige **FFmpeg ≥ 6.0**. Não há testes automatizados nem linter configurado. Para validar, rode o app e use a ferramenta alterada; para checar a sintaxe: `venv/bin/python -m py_compile swissft.py config_manager.py core/*.py ui/*.py tabs/*.py`.

## Arquitetura

```
swissft.py          SwissftApp: janela, barra lateral, troca de páginas (tkraise), lista TOOLS
config_manager.py   ~/.swissft_config.json (tema + pasta inicial por aba; lê ~/.ronop_config.json se o novo não existir)
core/               sem Tkinter, pode rodar em threads
  ffmpeg.py         probe() -> MediaInfo, extract_frame() -> PIL.Image, FFmpegProcess (progresso + cancelar),
                    constantes H264_ARGS / EVEN_DIMENSIONS, mp4_audio_args()
  timeutil.py       format_time / parse_time (hh:mm:ss.mmm)
ui/
  base_tab.py       BaseTab, AppContext, FileField, primary_button, section
  job_runner.py     JobRunner (barra de status no rodapé) + Job
  dialogs.py        info/warning/error/ask_yes_no via CTkMessagebox
  thumb_grid.py     grade de miniaturas com seleção ordenada (PDF e Vídeo -> Imagens)
  reorder_window.py janela de reordenar/remover itens antes de exportar
tabs/               uma ferramenta por página (subclasses de BaseTab)
```

### Convenções importantes

- **Nova ferramenta:** crie uma subclasse de `BaseTab` em `tabs/`, defina `TAB_NAME`, `ICON` e `SUBTITLE`, implemente `load_file(path)` (é chamado pelo diálogo e pelo drag & drop) e adicione a classe em `TOOLS` no `swissft.py`. A pasta padrão aparece sozinha na aba Configurar.
- **`TAB_NAME` é chave de configuração** (`default_folders` no JSON do usuário). Renomear uma aba faz o usuário perder a pasta salva.
- **Nunca rode o ffmpeg na thread da interface.** Use `self.runner.run(título, work, on_success=...)`; dentro de `work(job)`, chame `job.ffmpeg(args, duration)`. `args` não inclui `ffmpeg -y` (o `FFmpegProcess` já adiciona) e **o último argumento tem de ser o arquivo de saída**: em erro ou cancelamento esse arquivo é apagado. Os callbacks rodam na thread da interface. Passar `duration` dá uma barra de progresso real; sem ela, a barra fica indeterminada.
- Capture em variáveis locais o que `work` precisa (ex.: `duration = self.info.duration`) antes de chamar `runner.run`: o usuário pode carregar outro arquivo enquanto o job roda.
- **Diálogos:** use `ui.dialogs`, não `tkinter.messagebox`. Arquivo de saída: `self.ask_save_file(ext, filetypes, source=..., suffix=...)`, que sugere um nome, deixa o diálogo nativo confirmar a sobrescrita e recusa salvar por cima da entrada.
- **Drag & drop:** o `tkinterdnd2` injeta `drop_target_register`/`dnd_bind` em todo widget Tk. A `BaseTab` já se registra e faz o parse com `tk.splitlist`. Para receber vários arquivos, sobrescreva `on_files_dropped(paths)`.
- **Não use `self.grid` como atributo** em widgets (sobrescreve o método `grid()` do Tk). O mesmo vale para `pack`, `place`, `config` etc.
- Imagens em widgets CTk: use `ctk.CTkImage` e guarde a referência num atributo (senão o GC apaga a imagem). O `tk.Canvas` do crop usa `ImageTk.PhotoImage`.

### Particularidades de vídeo

- O ffmpeg **auto-rotaciona** ao decodificar. `MediaInfo.width/height` já devolvem as dimensões exibidas (consideram `rotation`), e os filtros (`crop`, `transpose`) operam sobre a imagem já girada. `MediaInfo.rotation` segue a convenção do ffprobe: graus **anti-horários**.
- Rotação rápida (sem perda): `-display_rotation:v:0 N -i in -c copy`. `N` é **absoluto** e anti-horário, então some à rotação existente (`info.rotation - graus_horários`). Só em MP4/MOV/M4V e só para rotações (espelhar exige recodificar).
- Saídas H.264 usam `H264_ARGS` (yuv420p) e precisam de dimensões pares (`EVEN_DIMENSIONS`, ou arredonde como no crop).
- Para cortar trechos: `-ss` **antes** do `-i` e `-t <duração>` depois (`TrimmableTab.range_args`/`duration_args`).
- Áudio em MP4: `mp4_audio_args(info)` copia quando o codec é compatível e converte para AAC quando não é.

## Dependências

Fixadas em `requirements.txt` (`customtkinter`, `CTkMessagebox`, `tkinterdnd2-universal`, `pillow`, `PyMuPDF`). O `venv/` fica dentro do repositório, mas está no `.gitignore`.
