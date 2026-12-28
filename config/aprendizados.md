# Manual vivo do guizo

Tudo que o Rafael aprovou ou corrigiu vira regra aqui. O robô lê este arquivo antes de escolher pauta,
escrever, escolher foto e revisar a arte. Regra daqui vale MAIS que as regras gerais do código.
Para ensinar algo novo: acrescente uma linha na seção certa (dá pra editar pelo celular no GitHub).

## Pauta
- Rolê, evento e gastronomia vêm primeiro. É o que faz a pessoa seguir o guizo.
- Tempo/clima só com impacto concreto em Cascavel (alagou, destelhou, caiu árvore, faltou luz, granizo). Previsão, aviso genérico e "raio" NUNCA: toda cidade tem raio, não agrega nada.
- No máximo 1 post de tempo por dia.
- O que traz SEGUIDOR é conteúdo autoral com dado nosso (o post do temporal trouxe 35 seguidores): números, bairros, "quanto choveu", ranking, o que muda pra pessoa. Divulgação de evento/lugar dá visualização mas quase não traz seguidor: no máximo 1 divulgação pura por dia, e nunca o dia inteiro só de divulgação.
- Post de interação (complete a frase, "rolê ou sofá?") não funciona com a página pequena: desligado.
- Semana de chuva forte: 1 post autoral com os milímetros e a previsão dia a dia (no máximo 1 por semana; só tempo não é legal).
- Notícia séria tem que ser completa: bairros atingidos, números, o que fazer e contatos úteis. Notícia vaga ("teve temporal") não serve: a pessoa lê e pensa "e daí?".
- "Cidade que muda" é pauta boa e NÃO é notícia morna (referência: @sitetoledonews, 23/12): obra começando, reforma (ex.: Centro de Eventos), inauguração, investimento, loja ou serviço novo, mudança no trânsito, prédio público. A capa é a FOTO REAL do lugar/obra (da matéria ou da Prefeitura) com a manchete embaixo, e o texto diz o que muda pra quem mora em Cascavel.
- Utilidade que a pessoa salva e manda no grupo (o que abre e fecha, horários, telefones, "onde virar o ano") vale mais que nota morna. Só com horário publicado para ESTE ano.
- Antes de sair, o editor-chefe lê o post como um morador que nunca ouviu falar do assunto: o que é, quando, onde, quanto, o que muda pra mim. "Mais detalhes em breve" é proibido: ou responde, ou não sai. (Feirão da Apae saiu sem local nem horário em 12/12.)
- Falta de água, luz, calor e serviço com prazo (concurso, vagas, IPVA) vêm antes de tudo e não envelhecem em um dia: valem enquanto a pessoa ainda precisa. Notícia de ontem se conta como de ontem ("no sábado"), nunca "acordou com". (27/12)
- Reserva: em dia fraco sai um post útil de `config/reserva/` (com `rascunho: true` ele espera o ok do Rafael).
- Quadro fixo: VAGAS DA SEMANA (Agência do Trabalhador), 1 vez por semana, com o número no título, as funções e onde ir. (28/12)
- Pergunta que todo mundo faz vira título: "Vai chover na virada?" em vez de "42 mm até quinta". (27/12)
- Post de evento responde o básico em 2 linhas: o que é (pra quem nunca ouviu falar), de quando até quando, horário e entrada. Endereço completo não precisa. Sem data em fonte nenhuma, não sai. (Rafael, 26/12, sobre o Show Rural 2027.) Evento que volta todo ano tem ficha em `config/eventos_fixos.yaml`.
- Evento fechado, só para convidados, cancelado ou esgotado não entra em nada.
- Polícia e acidente: só os de maior repercussão (morte, grande engavetamento, crime que a cidade inteira comenta), no máximo 1 por dia. Nunca vítima identificável, placa legível nem sangue. Briga, furto e acidente leve: não.
- Em divulgação de lugar ou evento, convidar o perfil para colab e marcar. Foco num único dia/assunto deixa o post mais forte (ex.: Esquenta só no domingo).

## Texto
- Escreve como gente de Cascavel mandando no grupo dos amigos, sem cara de release nem de IA.
- Nunca inventar horário, preço ou sessão: se não está na fonte, manda ver no perfil/site do lugar.

## Foto
- Foto em TUDO: capa, slide 2, slide 3, story e capa do reel. Nunca capa só amarela ou só texto quando dá pra ter foto.
- Promoção/divulgação: foto bonita ocupando a tela inteira com o nosso texto por cima (padrão Planeta Park). Cartaz pequeno no meio da capa é fraco (erro do post da Yuu): o cartaz vai pro slide 2.
- Rolê, comida, evento sem foto boa: imagem de IA no padrão herói (assunto grande e nítido no meio/alto, base escura pro texto), crédito minúsculo "Imagem ilustrativa (IA)". Padrão aprovado: lista dos 4 pastéis (02/12).
- Previsão do tempo da semana (post autoral com os milímetros) pode usar imagem IA de chuva genérica quando o banco não tem foto boa: é previsão, não foto de fato acontecido. Estrago real de temporal continua sem IA.
- Notícia de cidade (obra, reforma, inauguração): foto REAL da matéria ou da Prefeitura, com crédito "Foto: fonte". Foto de órgão público (Prefeitura, governo, polícia, bombeiros) é a primeira opção.
- Imagem IA de Cascavel nunca tem mar, praia, montanha ou neve, nem bicho/lugar específico que a cidade pode não ter.
- Notícia real (polícia, acidente, cidade, tempo): NUNCA IA. Foto real de banco do mesmo tipo de coisa (temporal, cratera, viatura), crédito "Imagem ilustrativa".
- Notícia sem foto própria usa o nosso banco de fotos reais (`config/banco_fotos.yaml`): viatura da PMPR, bombeiros, Samu, obra, torneira, Catedral e vista aérea de Cascavel, com crédito do autor.
- Nada de foto de pessoa famosa/ator: em filme, usar ambiente (cinema, pipoca, tela) em vez do pôster com o rosto do ator.
- Lista de lugares: foto grande do prato + a logo real de cada lugar.

## Arte
- Tem que parecer página grande e profissional, sem cara de IA. Texto sempre legível; se não dá pra ler no celular, está reprovado.
- Story precisa ser natural e bonito; story amontoado e ilegível foi reprovado ("terrivelmente feio").
- Créditos pequenos e transparentes, nunca chamando atenção.
- Referências aprovadas: lista dos 4 pastéis (02/12), post do Planeta Park, Esquenta domingo (02/12).

## Reels
- Cartaz no reel tem que aparecer GRANDE, ocupando a largura da tela (o do Anjo do Natal ficou pequeno).
- Horário e data: vale o que está escrito no cartaz do evento. Nunca publicar horário diferente do cartaz.
- Capa do reel (grade do perfil) sempre com foto cheia, nunca fundo amarelo liso.
- Cortes no ritmo da música, curto e rápido (reel comprido cansa).
- Música: o Instagram descarta a música enviada pelo robô, então vai a nossa trilha embutida no vídeo (23/12).
- Terça, quarta e domingo o reel é de SERVIÇO: um assunto só, uma informação por vez, "Segue o guizo" no fim (28/12). O de agenda tem o pior alcance.
- Foto fraca ou sem foto no evento: imagem IA bem feita do assunto (ex.: Papai Noel genérico bem feito em vez da foto ruim da Casinha).
- Cartaz sem moldura: integrado à tela, de ponta a ponta, se dissolvendo no fundo (estilo do pôster do 500).

## Operação
- Nada publicado entre 0h e 7h (vale também pra resposta de comentário e pro plantão).
- Capa só de texto é o último recurso: antes o robô tenta imagem IA (rolê, evento, novidade, conversa) ou foto de banco (notícia).
- Cartaz de evento que o robô achou sozinho vai pro slide 2; de capa só o cartaz que o Rafael mandar de propósito.
- Só API oficial. Nada de seguir/deixar de seguir, direct em massa ou leitura de outros perfis quando a Meta recusa.
- Story NUNCA repete post nem reel do feed: o Rafael reposta na mão. Story do robô é só conteúdo exclusivo de story, e bonito.
- Lista e divulgação aprovadas pelo Rafael podem ir direto, sem pedir aprovação.
- Fiscal (24/12): o GitHub pula horários. `state/grade.json` diz o que já saiu no dia e `src/fiscal.py --resumo` mostra o que falta; o `fiscal.yml` chama o atrasado.
- Post com hora marcada vai em `config/fila/nome.json` com `publicar_em` (cabem vários). Sem hora = rascunho.
- Antes de mexer no código: `python testes/testa_robo.py`. Agenda e reel: rodar com dry_run 1 e OLHAR as páginas (foi assim que apareceram a festa fechada da Bielle e o domingo sem evento).

## Desempenho
(seção automática: o robô reescreve toda segunda com os números reais; não editar à mão)
- Atualizado em 21/12/2026 com 59 posts dos últimos 30 dias (números reais da API). Alcance típico (mediana): 50 contas por post.
- Saíram da curva: "Planeta Park tá chegando em Cascavel" (novidade, alcance 8237, 55 envios); "Planeta Park abre quarta: preços e horários" (evento/rolê, alcance 7048, 163 envios); "Funk 360º chega à 5ª edição no Bielle Club" (evento/rolê, alcance 4514, 15 envios); "Noite de Charlie Brown Jr no Hooligans Pub" (evento/rolê, alcance 2734, 30 envios). Procure a próxima pauta parecida com essas (sem repetir o assunto).
- Por tipo de pauta (alcance mediano): novidade = 150 (5 posts); agenda = 55.5 (4 posts); evento/rolê = 50 (25 posts); bombou = 46 (4 posts); reel = 44 (8 posts); cidade = 39 (5 posts); alerta = 38 (3 posts); post de conversa = 37 (3 posts).
- Por capa (alcance mediano): com foto = 56 (43 posts); só texto = 37 (11 posts).
- Por horário (alcance mediano): tarde (12h às 18h) = 56.5 (26 posts); noite (depois das 18h) = 49 (15 posts); manhã (até 12h) = 38.5 (18 posts).
- Envios somados: 306; salvos: 22. Envio é o que faz o post sair da bolha dos seguidores: pauta que a pessoa manda no grupo vale mais que pauta que ela só curte.
- Portão de qualidade: arte nota 8+ teve alcance mediano 65; abaixo de 7, 56.
- 17 de 59 posts não tiveram nenhuma curtida nem envio. Na dúvida entre postar algo morno e pular, pule.

- Nota baixa não sai: se a revisão da arte der menos que 5, o post não é publicado e vai um aviso no Telegram (22/12: "Semana do Natal: comércio até h", nota 2, saiu e teve de ser apagado). Na capa de número, o número leva a unidade junto (22h, 30 mm) e o título fica inteiro.

- Nenhum dia sem post: se até a rodada da tarde (16h em diante) não saiu nada no feed, o robô tenta um evento em destaque em vez de pular (23/12 passou em branco).

- A mesma foto ilustrativa não aparece em mais de 2 posts seguidos (23/12: a árvore de Natal foi usada 3 vezes e o post teve de ser refeito). Se o GitHub pular a rodada do post, o plantão faz o post do dia depois do meio-dia.
