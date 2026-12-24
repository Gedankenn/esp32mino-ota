# Operação da bancada · Mino OTA

[Voltar à apresentação](../README.md) · Ambiente específico da Stella//Corp. Estes procedimentos pressupõem acesso ao meu servidor, à rede local e aos arquivos de confiança.

**Uma recuperação fixa e uma aplicação A.** Sem B, SoftAP, servidor HTTP na placa ou distribuição em lote. A placa conecta à rede Wi-Fi 2,4 GHz provisionada e é cliente HTTPS do hub. O operador cadastra cada placa, acompanha a telemetria e confirma o binário e o MAC de cada ordem. Se a aplicação falhar, a recuperação aguarda nova autorização.

**Painel apenas na LAN:** https://192.168.5.245:8144/ (omaserver). `ota.stellacorp.com.br` é a identidade TLS e o nome HTTP configurado no firmware; a conexão é direta ao IP privado. Não depende de registrar o nome em DNS ou de publicar um túnel. O painel exige a chave de administrador. Antes de acessá-lo, confira o certificado com a CA local recebida por canal confiável. Não ignore alertas TLS. Não cole segredos em chats nem URLs.

## Mapa da flash · ABI 2

O [anúncio](https://meli.la/2odadth) identifica o C3, não certifica a capacidade. O instalador exige C3 com **4 MiB**. Este layout substitui o anterior por USB; nunca envie uma aplicação v2 a uma placa com layout v1.

| Início | KiB | Partição | Uso |
|---:|---:|---|---|
| `0x000000` | 32 | Bootloader IDF | Segundo estágio, seleção e rollback; ROM interna |
| `0x008000` | 4 | Tabela | [partitions.csv](../partitions.csv) |
| `0x009000` | 16 | nvs | Sistema e rádio |
| `0x00D000` | 8 | otadata | Dois setores de **metadados**, não dois apps |
| `0x00F000` | 4 | phy_init | PHY |
| `0x010000` | 1408 | factory | **Mino Recovery**: Wi-Fi, HTTPS, telemetria e instalação |
| `0x170000` | 2432 | ota_0 | **A**: única aplicação de produto, até 2.490.368 bytes incluindo assinatura |
| `0x3D0000` | 16 | mino_cfg | NVS da base: rede, CA, token da placa e última ordem consumida |
| `0x3D4000` | 176 | appdata | NVS do projeto; fim exclusivo `0x400000` |

O “bootloader de rede” é o conjunto do segundo estágio padrão e da imagem `factory` assinada. A pilha Wi-Fi não cabe nos 32 KiB do segundo estágio. Só a recuperação inclui o instalador. O OTA não altera o bootloader, a tabela, a recuperação nem a área de dados do projeto. Não há isolamento de hardware contra código assinado malicioso.

## Primeira instalação

No omaserver: `cd ~/Projects/esp32mino-ota && source ~/.local/share/mino-ota/venv/bin/activate`. Em outra máquina, providencie Docker, uma venv Python 3.12 com `pip install -r hub/requirements.txt` e os arquivos públicos da instalação. Para gravar via USB em outro computador, copie `build-factory/` e as chaves **públicas** `ca.pem` e `release.pem` para as mesmas posições relativas. Não copie a chave privada. A chave privada `signing.pem` é local do ambiente de build. Nunca a distribua às placas. Mantenha backup seguro e não gere outra ao recompilar.

```sh
# Uma vez por nova família, SOMENTE se não existir chave em uso:
(umask 077; test -e signing.pem || openssl genrsa -out signing.pem 3072)
# ESP-IDF v5.5.7 em Docker. Cada build usa seu próprio sdkconfig.
tools/build recovery
tools/build app 3
# Troque a porta pelo ESP identificado; não assuma ttyACM0.
PORT=/dev/serial/by-id/SEU_ESP32_C3
python tools/flash.py "$PORT"            # identifica chip, MAC e flash, pode resetar
```

1. No omaserver, a credencial administrativa fica em `~/.config/mino-ota/admin.token` (0600). Consulte-a em terminal privado. O servidor não recebe sua senha Wi-Fi.
2. No painel, **Cadastrar placa** → nome e MAC base Wi-Fi STA exibido por esptool. Copie o token individual mostrado uma única vez. O banco guarda só seu hash. Para trocar, revogue, recadastre o mesmo MAC e reprovisione pelo cabo.
3. Use **placa nova** ou faça backup antes. `python tools/flash.py "$PORT" --write` confirma o modelo/tamanho e verifica a imagem de recuperação. Informa-se no terminal o SSID, a senha WPA2 e o token. A CA padrão é `~/.config/mino-ota/ca.pem`; use `--ca CAMINHO` se necessário. O instalador grava bootloader, tabela, otadata, recuperação e `mino_cfg`, não apaga a flash inteira nem grava eFuses. Não use `idf.py flash` do produto. O antigo A não é selecionado. Credenciais em NVS não têm proteção contra leitura física.
4. Ao aparecer **Recuperação**, selecione a placa. Escolha `build/mino-app-v2.bin` em **Verificar assinatura** ou uma imagem já verificada na biblioteca. Verifique MAC, versão e SHA-256 em **Revisar envio**. Só **Confirmar envio** enfileira uma ordem. Se o download não começar em cinco minutos a ordem expira; uma nova confirmação é necessária. Não envie `-unsigned.bin`, `bootloader.bin` nem `mino-recovery-v2.bin`.

## Estados e falhas

- Recuperação e A enviam `POST /v1/check` com token Bearer por placa, MAC, modo, versão, RSSI, heap, uptime, motivo de reset IDF e última ordem. Intervalo nominal 15 s; reconexão progressiva até 60 s. Telemetria recente na ficha, histórico de até 120 amostras e 25 ordens por consulta. As amostras da placa são limpas após 24 h na próxima comunicação. O painel sinaliza offline após 60 s sem contato.
- `0` significa aguardar. Uma autorização retorna `id versão bytes sha256`. Em A só se aceita versão superior. A seleciona `factory` e reinicia **antes** de sobrescrever qualquer byte de si mesma. Em recuperação admite reinstalação manual inclusive de uma versão anterior. A conta como indisponível durante a manutenção; não há restauração automática da versão anterior.
- A recuperação persiste o ID antes da transferência. Apenas ela baixa `GET /v1/image/{id}`; o hub autoriza uma única entrega para aquela identidade. O binário é validado no hub com a chave pública e na placa por SHA-256, alvo, ABI, versão, tamanho e assinatura RSA-PSS 3072 do IDF. Gravação sequencial de 2 KiB, timeout de I/O 10 s e limite verificado entre leituras de 180 s. Só a verificação completa libera boot em A.
- Perda de energia durante a gravação, download inválido ou retorno a `factory` com a ordem consumida: aguarda nova ordem. Não há reenvio automático da imagem falha. Enquanto não houver contato o servidor pode exibir o último estado. **Entregue** não significa instalado. Cancelamento só antes da entrega; não desfaz dados já baixados e a placa pode já ter saído de A.
- Primeiro boot de A: `NEW → PENDING_VERIFY`. Em até 45 s exige autoteste local e resposta do hub para a ordem e a versão corretas antes de confirmar. Nos boots seguintes o limite de 45 s cobre a inicialização local, sem exigir o hub. Reset antes da confirmação devolve o controle à recuperação. O hub só exibe **Confirmada** quando o mesmo dispositivo relata A fora de teste, mesma versão e ordem. Perder o hub depois da confirmação não para o produto. Um panic/watchdog reconhecido na entrada de A ou erro de autoteste redireciona à recuperação. Se falhar antes de executar esse código já confirmada, use o jumper.
- **Resgate físico:** reservar GPIO4. Segurar GPIO4 em GND ao reiniciar por pelo menos 5 s, depois soltar. Isso limpa a seleção OTA, preserva NVS e entra em `factory`. Não é BOOT/GPIO9. Não aterrar pino dirigido por periférico. Rede trocada, NVS ilegível ou recuperação danificada exigem USB. Não há AP alternativo.

Para outro projeto, implemente [product_start_and_check](../main/product.c), inicialize tarefas e retorne sucesso somente após os testes necessários. O exemplo verifica heap após 3 s. Para dados use `nvs_flash_init_partition("appdata")` e `nvs_open_from_partition`. Aumente `tools/build app 4` e seguintes. A ABI é compartilhada; use o MAC correto. Não há Secure Boot por hardware nem anti-rollback por eFuse.

## Operação do hub

- `systemctl --user status mino-ota` e `journalctl --user -u mino-ota`. Serviço [systemd](../hub/mino-ota.service), código ativo `~/mino-ota/`, venv `~/.local/share/mino-ota/venv`, dados `~/.local/share/mino-ota/data/fleet.sqlite`. Backup consistente: usar SQLite backup, preservar a sequência de ordens e proteger dados e chaves fora do webroot.
- `~/.config/mino-ota/` privado: `ca.pem` pública e `ca.key` privada para renovação, `tls.pem`/`tls.key` para HTTPS, `release.pem` pública extraída de `signing.pem` com `openssl pkey -in signing.pem -pubout -out ~/.config/mino-ota/release.pem`, `admin.token` aleatório de 32 bytes em hexadecimal. Reiniciar o serviço após trocar o token de administrador. Só a CA pública vai para a NVS. Monitorar `openssl x509 -in ~/.config/mino-ota/tls.pem -noout -dates`. Renovar sob a mesma CA com SAN `ota.stellacorp.com.br` e `192.168.5.245` antes do vencimento. O relógio da placa começa ao menos na data de compilação e sincroniza por SNTP; se o certificado começar depois do build, é preciso acertar a hora para validar TLS.
- Para atualizar a instalação: copie somente `hub/{server.py,app.css,app.js,index.html,archivo.woff2,OFL-Archivo.txt,requirements.txt}` para `~/mino-ota/`, preserve dados e segredos; instale `hub/mino-ota.service` em `~/.config/systemd/user/`, `systemctl --user daemon-reload && systemctl --user restart mino-ota`. O serviço escuta apenas em `192.168.5.245:8144`; firewall limitado à LAN da casa. Não há DNS público ou túnel para este painel.

## Verificar

Com as duas imagens compiladas (aplicação v2 ou superior) e as chaves públicas configuradas, execute `tests/run.sh`. `python tests/browser_check.py` usa Chromium (`/usr/sbin/chromium`) e Playwright (`pip install playwright==1.66.1`), banco temporário e servidor isolado; não cadastra placas reais. Os testes usam o binário assinado de verdade. Os builds verificam papel pelo CMakeCache, limites, configuração e assinatura. Referências: [OTA do IDF](https://docs.espressif.com/projects/esp-idf/en/v5.5.7/esp32c3/api-reference/system/ota.html) e [bootloader](https://docs.espressif.com/projects/esp-idf/en/v5.5.7/esp32c3/api-guides/bootloader.html).

**Bancada pendente:** confirmar 4 MiB, STA e TLS reais, primeiro envio e substituição de A, corte de energia na gravação, rejeição de chave incorreta, autoteste travado, retorno após panic e resgate por GPIO4 com preservação de dados. Não confundir validação no host com homologação na placa.
