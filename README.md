# Mino OTA

**Firmware e telemetria para os ESP32-C3 SuperMini da minha bancada.**

[Por que um slot?](#por-que-um-slot) · [Painel](#painel) · [Mapa da flash](#mapa-da-flash) · [Testes](#testes) · [Caderno de bancada](docs/bancada.md)

![Mino OTA, tela de entrada da StellaCorp com a ilustração do ESP32-C3 SuperMini](docs/mino.png)

Quero poder trocar o projeto de uma placa sem ter que levar o notebook até ela. E, se a atualização falhar no meio, quero que a placa volte a aparecer no meu servidor e espere por mim.

O Mino é a base que escrevi para isso. O **ESP32-C3** inicia as conexões por Wi-Fi. O **omaserver** guarda as imagens assinadas, recebe telemetria e registra qual placa eu autorizei a atualizar. O painel fica na rede local. Este repositório mostra o projeto como eu o uso, com decisões específicas da minha infraestrutura.

## Por que um slot?

Em 4 MiB de flash, preferi reservar **2.432 KiB para a aplicação** a manter duas versões do produto no dispositivo. A outra imagem é uma recuperação independente, com Wi-Fi, HTTPS e o código que grava o firmware. Ela não inicia os periféricos do projeto.

A escolha tem um custo: durante a gravação, a aplicação antiga deixa de existir. Se o novo firmware não passar no primeiro boot, **a placa volta à recuperação, não à versão anterior**. Posso selecionar outra imagem no painel, inclusive uma versão antiga, e autorizar uma nova tentativa.

```mermaid
flowchart TD
    B[Bootloader do ESP-IDF] -->|Primeiro uso ou resgate| R[Recuperação fixa]
    B -->|Imagem confirmada| A[Aplicação A]
    A -->|Ordem para este MAC| R
    R -->|Nova ordem| D[Baixar e gravar A]
    D -->|Imagem verificada| T[Primeiro boot de A]
    D -->|Transferência ou assinatura falhou| R
    T -->|Autoteste e resposta do hub em até 45 s| A
    T -->|Falha ou reinício antes da confirmação| R
```

O bootloader de segundo estágio só escolhe a imagem. A rede roda em `factory` e em A. **Somente `factory` grava A**. Antes de começar, ela seleciona a si mesma para o próximo boot e persiste o número da ordem. Assim, uma queda de energia durante o download não deve provocar uma sequência de tentativas com o mesmo binário.

## Painel

![Painel Mino com uma placa de teste em recuperação, curva de sinal Wi-Fi, métricas, firmware e histórico](docs/frota.png)

*Captura do [teste de navegador](tests/browser_check.py), com MAC e telemetria simulados em uma base descartável. A imagem v3 passou pelo verificador de assinatura real.*

Na lista vejo quem respondeu no último minuto. Ao abrir uma placa, confiro o sinal, o heap livre, o tempo desde o boot e a causa do último reset. O painel separa **verificar um arquivo** de **autorizar a instalação**. Antes de confirmar, vejo o MAC, a versão, o tamanho e o SHA-256 completo.

| Estado da ordem | O que o hub sabe |
| :-- | :-- |
| Na fila | Autorizei uma placa e um arquivo. A ordem expira se a entrega não começar em cinco minutos. |
| Entregue | O hub liberou o download uma vez. Não há confirmação de gravação. |
| Em teste | A nova aplicação iniciou e se identificou com a ordem e a versão esperadas. |
| Confirmada | A placa informou que saiu do modo de teste na versão autorizada. |
| Falhou | A tentativa terminou sem confirmação ou a ordem expirou. A próxima exige outra autorização. |

Depois da confirmação, a aplicação pode iniciar sem o hub. Se o servidor estiver fora do ar, ela continua executando o projeto e tenta restabelecer a conexão.

## Mapa da flash

Layout **ABI 2** para o alvo de **4 MiB**. Os tamanhos abaixo incluem o espaço reservado para assinatura nas partições executáveis.

| Início | Região | KiB | O que fica ali |
| :-- | :-- | --: | :-- |
| `0x000000` | Bootloader e tabela | 36 | Segundo estágio e mapa de partições |
| `0x009000` | Sistema | 28 | NVS, metadados OTA e PHY |
| `0x010000` | `factory` | **1.408** | Recuperação fixa |
| `0x170000` | `ota_0` | **2.432** | Única aplicação de produto |
| `0x3D0000` | `mino_cfg` | 16 | Rede, confiança TLS, identidade e última ordem |
| `0x3D4000` | `appdata` | 176 | Dados persistentes do projeto |

No build de referência, a recuperação v1 e a aplicação v3 assinadas ocupam **900 KiB cada**. A tem **1.532 KiB de folga**. O `v2` de `mino-app-v2.bin` identifica a ABI, não a versão do firmware.

## Onde está cada decisão

| Código | Responsabilidade |
| :-- | :-- |
| [main/main.c](main/main.c) | Wi-Fi em modo estação, telemetria, prazo de inicialização e retorno à recuperação |
| [main/ota.c](main/ota.c) · [main/stream.c](main/stream.c) | Download em blocos de 2 KiB, verificação e seleção de boot |
| [main/product.c](main/product.c) | Entrada para os drivers e o autoteste de cada projeto |
| [partitions.csv](partitions.csv) · [sdkconfig.defaults](sdkconfig.defaults) | Contrato de flash, watchdog, assinatura e resgate por GPIO4 |
| [hub/server.py](hub/server.py) | FastAPI, SQLite, autenticação por placa e ordens de instalação |
| [hub/index.html](hub/index.html) · [CSS](hub/app.css) · [JavaScript](hub/app.js) | Interface sem CDN, no padrão gráfico da Stella//Corp |

## Limites de confiança

`ota.stellacorp.com.br` é o nome que o firmware verifica no certificado e envia no cabeçalho HTTP. A rota aponta para um endereço privado. A placa não abre servidor HTTP nem cria um ponto de acesso.

O hub confere a assinatura RSA-PSS de 3.072 bits antes de aceitar o arquivo. A recuperação verifica a transferência e a imagem antes de selecionar A. Cada placa tem um token revogável, separado da chave do operador. A chave que assina o firmware fica fora do hub web.

**Este código público não dá acesso à bancada.** Credenciais, certificados da instalação, chaves, banco e binários provisionados ficam fora do Git. A assinatura protege o caminho de atualização. Não habilitei Secure Boot por eFuse nem criptografia da flash contra acesso físico.

## Testes

| Camada | Evidência |
| :-- | :-- |
| ESP-IDF 5.5.7 | [Builds separados](tools/build), [checagem dos artefatos](tests/check_build.py) e verificação das assinaturas |
| Host | [Duas suítes em C e sete testes Python](tests/run.sh), incluindo transferência interrompida, autorização por MAC, expiração e recusa de imagem adulterada |
| Navegador | [Chromium com hub isolado](tests/browser_check.py): cadastro, telemetria, revisão, confirmação, cancelamento e revogação |
| Placa física | **Pendente:** confirmar a capacidade da flash, testar queda de energia durante a escrita, falha no primeiro boot e resgate pelo GPIO4 |

O [caderno de bancada](docs/bancada.md) registra como faço o provisionamento USB e opero o serviço. Os comandos pressupõem meu ambiente e minhas chaves, não uma instalação genérica.

---

**Stella//Corp** · [Gedankenn](https://github.com/Gedankenn) · Tipografia [Archivo, SIL OFL 1.1](hub/OFL-Archivo.txt)
