"""Testes sem rede e sem publicar nada:  python testes/testa_robo.py"""
import io, json, os, sys, tempfile, unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))
import fiscal, revisor  # noqa: E402

B = fiscal.BRT
QUI = lambda h, m=0: datetime(2026, 12, 24, h, m, tzinfo=B)


class Pasta(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.r = Path(self.t.name)
        (self.r / "config" / "fila").mkdir(parents=True); (self.r / "state").mkdir()
        (self.r / "config" / "settings.yaml").write_text("ativo: true\nreel_dias: [0, 3, 4, 5]  # x\n")
    def tearDown(self): self.t.cleanup()
    def feito(self, *slots, quando=QUI(8)):
        for s in slots: fiscal.anota(s, "inicio", self.r, quando); fiscal.anota(s, "feito", self.r, quando)


class Fiscal(Pasta):
    def test_madrugada_nada(self):
        for h in (0, 3, 6): self.assertIsNone(fiscal.atrasado(self.r, QUI(h, 50)))
        self.assertIsNone(fiscal.atrasado(self.r, QUI(23, 45)))
    def test_ordem_do_dia(self):
        self.assertIsNone(fiscal.atrasado(self.r, QUI(7, 12)))
        self.assertEqual(fiscal.atrasado(self.r, QUI(7, 30)), ("clima", "clima"))
        self.feito("clima")
        self.assertEqual(fiscal.atrasado(self.r, QUI(9)), ("post", "post_manha"))
        self.feito("post_manha")
        self.assertIsNone(fiscal.atrasado(self.r, QUI(9)))
        self.assertEqual(fiscal.atrasado(self.r, QUI(12)), ("destaque", "destaque"))
    def test_quinta_agenda_e_reel(self):
        self.feito("clima", "post_manha", "destaque")
        self.assertEqual(fiscal.atrasado(self.r, QUI(18)), ("agenda", "agenda"))
        self.feito("agenda")
        self.assertEqual(fiscal.atrasado(self.r, QUI(20)), ("reel", "reel"))
    def test_quarta_sem_reel(self):
        d = datetime(2026, 12, 23, 20, 0, tzinfo=B)
        self.assertNotIn("reel", [x[0] for x in fiscal.situacao(self.r, d)])
    def test_desiste_apos_duas(self):
        for _ in range(2): fiscal.anota("reel", "inicio", self.r, QUI(20)); fiscal.anota("reel", "falhou", self.r, QUI(20))
        self.assertIn(("reel", "reel", "desistiu"), fiscal.situacao(self.r, QUI(20, 30)))
    def test_falhou_uma_tenta_de_novo(self):
        self.feito("clima", "post_manha", "destaque", "agenda")
        fiscal.anota("reel", "inicio", self.r, QUI(20)); fiscal.anota("reel", "falhou", self.r, QUI(20))
        self.assertEqual(fiscal.atrasado(self.r, QUI(20, 30)), ("reel", "reel"))
    def test_vazio_espera_e_tenta_de_novo(self):
        self.feito("clima")
        fiscal.anota("post_manha", "inicio", self.r, QUI(8, 30)); fiscal.anota("post_manha", "vazio", self.r, QUI(8, 32), motivo="nada serviu")
        self.assertIsNone(fiscal.atrasado(self.r, QUI(9)))
        self.assertEqual(fiscal.atrasado(self.r, QUI(9, 50)), ("post", "post_manha"))
        fiscal.anota("post_manha", "inicio", self.r, QUI(9, 50)); fiscal.anota("post_manha", "vazio", self.r, QUI(9, 52))
        self.assertIsNone(fiscal.atrasado(self.r, QUI(11, 10)))
        self.assertIn(("post_manha", "post", "vazio"), fiscal.situacao(self.r, QUI(11, 10)))
    def test_feed_fechado(self):
        (self.r / "state" / "feed_fechado.json").write_text('{"dia": "2026-12-24"}')
        self.feito("clima")
        self.assertIsNone(fiscal.atrasado(self.r, QUI(12)))
    def test_pausado(self):
        (self.r / "config" / "settings.yaml").write_text("ativo: false\n")
        self.assertIsNone(fiscal.atrasado(self.r, QUI(12)))
    def test_fila(self):
        f = self.r / "config" / "fila"
        (f / "b.json").write_text('{"publicar_em": "2026-12-24T11:30"}'); (f / "a.json").write_text('{"publicar_em": "2026-12-24T18:00"}')
        (f / "rascunho.json").write_text('{"titulo": "x"}'); (f / "torto.json").write_text("{nao é json")
        self.assertEqual([x.name for _, x in fiscal.fila(self.r)], ["b.json", "a.json"])
        self.assertEqual(fiscal.atrasado(self.r, QUI(11, 40)), ("pronto", "fila:b"))
        for _ in range(3): fiscal.anota("fila:b", "inicio", self.r, QUI(11, 40))
        self.assertNotEqual(fiscal.atrasado(self.r, QUI(12)), ("pronto", "fila:b"))
    def test_slot_por_cron_e_vencido(self):
        self.assertEqual(fiscal.slot_agora("post", "10 11 * * *", QUI(15)), "post_manha")
        self.assertTrue(fiscal.vencido("post_manha", QUI(15))); self.assertFalse(fiscal.vencido("post_manha", QUI(9)))
        self.assertTrue(fiscal.vencido("story", QUI(0, 30)))
        self.assertEqual(fiscal.slot_agora("post", "", QUI(18)), "post_tarde")
    def test_espera(self):
        self.feito("clima", "post_manha", "destaque", "agenda")
        self.assertEqual(fiscal.espera(self.r, QUI(19, 20)), 25 * 60 + 5)
        self.assertEqual(fiscal.espera(self.r, QUI(18, 30)), 0)
    def test_todo_cron_existe_no_workflow(self):
        y = (RAIZ / ".github/workflows/guizo.yml").read_text()
        for c in fiscal.CRON: self.assertIn(f'- cron: "{c}"', y); self.assertGreaterEqual(y.count(f'"{c}"'), 2, c)


class Revisor(unittest.TestCase):
    def test_titulos(self):
        for t in ("Semana do Natal: comércio até *h*", "Ingresso por R$ ", "Show no Centro de", "Abriu o bar...", "Festa undefined"):
            self.assertTrue(revisor.titulo_ruim(t), t)
        for t in ("Lojas abertas até as 22h hoje e amanhã", "Policlínica de *R$ 30 milhões* já tem 30% da obra pronta", "Rodízio pra casal por R$ 259,90 no Yuu",
                  "Amanhã as lojas fecham às 17h", "Onde virar o ano em *Cascavel*", "Zoo de Cascavel faz 48 anos", "Cascavel teve sensação de 38°C hoje"):
            self.assertEqual(revisor.titulo_ruim(t), "", t)
    def test_historico_real_sem_falso_alarme(self):
        h = json.loads((RAIZ / "state/history.json").read_text())
        ruins = [x["titulo"] for x in h if revisor.titulo_ruim(x["titulo"])]
        self.assertLessEqual(len(ruins), 2, ruins)
    def test_foto_repetida(self):
        from PIL import Image
        def jpg(p, lado=None, q=85):
            im = Image.open(p).convert("RGB")
            if lado: im = im.resize((lado, int(im.height * lado / im.width)))
            b = io.BytesIO(); im.save(b, "JPEG", quality=q); return b.getvalue()
        ia = RAIZ / "media/ia"
        with tempfile.TemporaryDirectory() as t, mock.patch.object(revisor, "CAPAS", Path(t) / "c.json"):
            revisor.guarda_capa(jpg(ia / "virada_brinde.jpg"), "Virada")
            self.assertEqual(revisor.ja_usada(jpg(ia / "virada_brinde.jpg", 500, 60)), "Virada")
            outras = [p for p in ia.glob("*.jpg") if p.read_bytes() != (ia / "virada_brinde.jpg").read_bytes()]  # o robô guarda cada foto com 2 nomes
            self.assertEqual([p.name for p in outras if revisor.ja_usada(jpg(p, 320))], [])
    def test_eventos(self):
        evs = [dict(nome="Show A", data="2026-12-26"), dict(nome="Show A", data="2026-12-26"), dict(nome="Velho", data="2026-12-20"),
               dict(nome="Longe", data="2027-01-09"), dict(nome="Festa", onde="Terrazzo", data="2026-12-26"), dict(nome="Sem data"),
               dict(nome="Exposição", data="2026-12-01", quando="até 30/12"), dict(nome="Torto", data="2026-13-40")]
        ok = revisor.eventos_validos(evs, date(2026, 12, 25), date(2026, 12, 27))
        self.assertEqual([e["nome"] for e in ok], ["Show A", "Sem data", "Exposição"]); self.assertEqual(ok[2]["data"], "2026-12-25")


class Equilibra(unittest.TestCase):
    def test_todos_os_dias_e_casas(self):
        E = [dict(nome=str(i), data=f"2026-12-{d}", onde=o) for i, (d, o) in enumerate([(25, "500"), (25, "Esquenta"), (26, "Zoo"), (26, "Fish"), (26, "500"),
             (26, "Esquenta"), (26, "Bielle"), (27, "Fish"), (27, "500"), (27, "Esquenta")])]
        r = revisor.equilibra(E, 7)
        self.assertEqual(len(r), 7); self.assertEqual({e["data"][-2:] for e in r}, {"25", "26", "27"})
        self.assertEqual([int(e["nome"]) for e in r], sorted(int(e["nome"]) for e in r))
        self.assertEqual({e["onde"] for e in r}, {"500", "Esquenta", "Zoo", "Fish", "Bielle"}); self.assertEqual(revisor.equilibra(E[:3], 7), E[:3])


class Fechado(unittest.TestCase):
    def test_convidados(self):
        V = lambda **k: revisor.bloqueado(dict(data="2026-12-27", **k))
        self.assertTrue(V(nome="Confra", info="Nesse dia não estará aberta ao público")); self.assertTrue(V(nome="Baile", preco="esgotado"))
        self.assertTrue(revisor.bloqueado(dict(nome="Confra Bielle", onde="Bielle Club", data="2026-12-26")))
        self.assertFalse(revisor.bloqueado(dict(nome="Baile Funk Edição Verão", onde="Bielle", data="2027-01-09")))
        self.assertFalse(V(nome="Open Caipirinha", onde="Fish*Me Bar", info="aberto ao público")); self.assertFalse(V(nome="Lista de convidados até 00h"))


class PaginaRuim(unittest.TestCase):
    def test_troca_foto_ou_tira(self):
        import main as m, writer
        E = lambda: [dict(nome="Open Caipirinha", data="2026-12-27", img="a"), dict(nome="Inventado", data="2026-12-27", img="b"), dict(nome="Bom", data="2026-12-27", img="c"), dict(nome="Bom 2", data="2026-12-27", img="d")]
        def rev(p, h, sf): sf |= {0, 1}; return {0: "cartaz de outra data", 1: "cartaz de outra data"}
        monta = mock.Mock(return_value=["novo"])
        with mock.patch.object(writer, "revisar_paginas", side_effect=rev), mock.patch.object(m, "_fotos") as f, \
             mock.patch.object(revisor, "confirmado", side_effect=lambda e: e["nome"] == "Open Caipirinha"):
            arq, evs = m._sem_paginas_ruins(list("012345"), E(), 1, monta, 2)
        self.assertEqual([e["nome"] for e in evs], ["Open Caipirinha", "Bom", "Bom 2"]); self.assertEqual(arq, ["novo"]); self.assertEqual(f.call_args[0][0][0]["nome"], "Open Caipirinha")


class Legenda(unittest.TestCase):
    def test_tira_so_o_reprovado(self):
        A, C, D = dict(nome="Show Rock no Hooligans"), dict(nome="Festa Terrazzo"), dict(nome="Feira do Teatro")
        l = "📍 AGENDA\n\n🗓 SEX 25\n🔹 22h Festa Terrazzo — Foz\n\n🗓 SÁB 26\n🔹 22h Show Rock no Hooligans — Pub\n🔹 9h Feira do Teatro\n\nSalva"
        r = revisor.limpa_legenda(l, [A, C, D], [A, D])
        self.assertEqual(r, "📍 AGENDA\n\n🗓 SÁB 26\n🔹 22h Show Rock no Hooligans — Pub\n🔹 9h Feira do Teatro\n\nSalva")
        self.assertEqual(revisor.limpa_legenda(l, [A, C], [A, C]), l)


class Publicar(unittest.TestCase):
    def setUp(self):
        os.environ["DRY_RUN"] = "0"
        import main; self.m = main
    def test_desfaz_quando_falha(self):
        with tempfile.TemporaryDirectory() as t:
            a = Path(t) / "h.json"; a.write_text('[{"quando":"1"},{"quando":"2"}]')
            def quebra(): raise RuntimeError("x")
            with self.assertRaises(RuntimeError): self.m._publicar(quebra, a, "2")
            self.assertEqual(json.loads(a.read_text()), [{"quando": "1"}])
            self.assertEqual(self.m._publicar(lambda: "id", a, "1"), "id"); self.assertEqual(len(json.loads(a.read_text())), 1)
    def test_meta_da_erro_mas_publicou(self):
        import instagram
        os.environ.update(IG_ACCESS_TOKEN="IGx", IG_USER_ID="1"); ig = instagram.IG()
        with mock.patch.object(instagram.time, "sleep"), mock.patch.object(ig, "_wait"), mock.patch.object(ig, "_post", side_effect=RuntimeError("timeout")):
            with mock.patch.object(ig, "_get", return_value={"status_code": "PUBLISHED"}): self.assertEqual(ig._publish("c1"), "c1")
            with mock.patch.object(ig, "_get", return_value={"status_code": "FINISHED"}), self.assertRaises(RuntimeError): ig._publish("c1")
    def test_segunda_pauta_uma_vez(self):
        os.environ.pop("GUIZO_SEGUNDA", None)
        with mock.patch.object(self.m, "cmd_post") as p:
            self.m._outra_pauta("x", None, None); self.m._outra_pauta("x", None, None); self.assertEqual(p.call_count, 1)
        os.environ.pop("GUIZO_SEGUNDA", None)


class PostInteiro(unittest.TestCase):
    """cmd_post do começo ao fim, com IA, navegador, Meta e GitHub de mentira."""
    def roda(self, pautas, notas, publica=None, tipos=None, editor=None):
        import art, instagram, main as m, news, writer
        t = Path(tempfile.mkdtemp()); (t / "state").mkdir()
        hist = [{"titulo": "Zoo de Cascavel faz 48 anos", "quando": (datetime.now(B) - timedelta(days=2, hours=-3)).strftime("%Y%m%d-%H%M"), "tipo": "NOVIDADE"}]
        (t / "h.json").write_text(json.dumps(hist)); (t / "seen.json").write_text("{}")
        ig = mock.Mock(); ig.post_image.side_effect = publica or (lambda *a, **k: "mid1"); ig.post_carousel.side_effect = publica or (lambda *a, **k: "mid1")
        P = lambda titulo: dict(titulo=titulo, tipo=(tipos or ["NOVIDADE"] * 9)[pautas.index(titulo)], legenda="oi", used=[{"key": titulo, "title": titulo}], hashtags=[])
        os.environ.pop("GUIZO_SEGUNDA", None); os.environ.pop("GITHUB_ACTIONS", None)
        cfg = {"perfil": {"hashtags_fixas": ["#Cascavel"]}, "nota_minima_arte": 7, "nota_bloqueio": 5}
        with mock.patch.multiple(m, HISTORY=t / "h.json", SEEN=t / "seen.json", _registra_qualidade=mock.DEFAULT, _avisa=mock.DEFAULT, collect=mock.Mock(return_value=[{"key": "a"}]),
                mark_seen=mock.DEFAULT, load_cfg=mock.Mock(return_value=cfg), _escolhe_foto=mock.Mock(return_value=(None, "")), _lista_pendente=mock.Mock(return_value=False),
                _combustivel_pendente=mock.Mock(return_value=False), _chuva_pendente=mock.Mock(return_value=False), _postou_ha_pouco=mock.Mock(return_value=False),
                _posts_hoje=mock.Mock(return_value=0), _push=mock.DEFAULT, _ia_ok=mock.Mock(return_value=False), time=mock.DEFAULT, _story_do_feed=mock.Mock(return_value=False)), \
             mock.patch.object(writer, "pick_and_write", side_effect=[P(x) for x in pautas]) as pick, mock.patch.object(writer, "aprofundar", return_value={}), mock.patch.object(writer, "editor_chefe", side_effect=lambda d, t: (editor or {}).get(d["titulo"], {})), \
             mock.patch.object(writer, "revisar_arte", side_effect=[{"nota": n} for n in notas]), mock.patch.object(news, "ja_circulou", return_value=[]), mock.patch.object(news, "materias_sobre", return_value=[]), mock.patch.object(writer, "pesquisar", return_value=""), \
             mock.patch.object(art, "shoot", return_value=[RAIZ / "media/x.jpg"]), mock.patch.object(instagram, "IG", return_value=ig):
            try: m.cmd_post()
            except RuntimeError: pass
        os.environ.pop("GUIZO_SEGUNDA", None)
        return [h["titulo"] for h in json.loads((t / "h.json").read_text())][1:], pick.call_count, ig
    def test_normal(self):
        h, n, ig = self.roda(["Abriu um café novo no Centro"], [8]); self.assertEqual((h, n), (["Abriu um café novo no Centro"], 1))
    def test_repetido_tenta_outra(self):
        h, n, ig = self.roda(["Zoológico de Cascavel faz 48 anos", "Abriu um café novo no Centro"], [8]); self.assertEqual((h, n), (["Abriu um café novo no Centro"], 2))
    def test_nota_baixa_tenta_outra_e_para(self):
        h, n, ig = self.roda(["Abriu um café novo no Centro", "Chegou loja de tênis no Neva"], [3, 2]); self.assertEqual((h, n), ([], 2)); self.assertFalse(ig.post_image.called)
    def test_titulo_quebrado_nao_sai(self):
        h, n, ig = self.roda(["Semana do Natal: comércio até h", "Abriu um café novo no Centro"], [9]); self.assertEqual(h, ["Abriu um café novo no Centro"])
    def test_meta_recusa_desfaz(self):
        def quebra(*a, **k): raise RuntimeError("meta")
        h, n, ig = self.roda(["Abriu um café novo no Centro"], [8], quebra); self.assertEqual(h, [])


class Basico(unittest.TestCase):
    def test_show_rural(self):
        import main as m, writer
        d = dict(titulo="Show Rural 2027", tipo="EVENTO", legenda="Show Rural 2027 vai ter 600 expositores 🚜\n\nÉ muito estande pra bater perna.\n\nVocê vai?", slide2_texto="Vai ter 600 expositores. Mais detalhes em breve.")
        m._completa_evento(d, dict(o_que_e="Feira do agro que acontece todo ano.", quando="1 a 5 de fevereiro, das 8h às 18h", entrada="de graça"))
        self.assertEqual(d["legenda"], "Show Rural 2027 vai ter 600 expositores 🚜\n\nFeira do agro que acontece todo ano.\n\n🗓 1 a 5 de fevereiro, das 8h às 18h\n🎟 Entrada: de graça\n\nÉ muito estande pra bater perna.\n\nVocê vai?")
        self.assertEqual(d["slide2_texto"], "Vai ter 600 expositores."); self.assertIn("1 a 5 de fevereiro", d["quando"])
        self.assertIn("todo ano", writer.evento_conhecido("O Show Rural vem aí")); self.assertEqual(writer.evento_conhecido("Baile funk"), "")
    def test_evento_sem_data_nao_sai(self):
        import news
        with mock.patch.object(news, "materias_sobre", return_value=[]):
            h, n, ig = PostInteiro().roda(["Festa grande vem aí no Centro", "Abriu um café novo no Centro"], [8], tipos=["EVENTO", "NOVIDADE"])
        self.assertEqual((h, n), (["Abriu um café novo no Centro"], 2))


class EmojiPartido(unittest.TestCase):
    def test_limpa(self):
        import writer
        t = {"a": ["Festa \ud83c", "ok 🎉", 3, None]}
        r = writer.limpa(t); self.assertEqual(r, {"a": ["Festa ", "ok 🎉", 3, None]}); json.dumps(r, ensure_ascii=False).encode()
    def test_ia_recebe_limpo(self):
        import writer
        c = mock.Mock(); c.messages.create.return_value = mock.Mock(usage=mock.Mock(input_tokens=1, output_tokens=1))
        with mock.patch.object(writer, "_client", return_value=c), mock.patch.object(writer, "_model", return_value="m"):
            writer._create("t", max_tokens=5, messages=[{"role": "user", "content": "x \ud83c"}])
        self.assertEqual(c.messages.create.call_args.kwargs["messages"][0]["content"], "x ")
    def test_reel_com_erro_nao_vira_feito(self):
        import main as m
        with mock.patch.object(m, "cmd_reel_agenda", side_effect=ValueError("x")), mock.patch.object(m, "cmd_reel_dica", side_effect=ValueError("x")), mock.patch.object(m, "_alerta_falha"), \
             mock.patch.object(m, "load_cfg", return_value={}), mock.patch.object(m, "_load", return_value=[]), self.assertRaises(ValueError):
            m.cmd_reel()


class EditorChefe(unittest.TestCase):
    def test_barra_e_tenta_outra(self):
        h, n, ig = PostInteiro().roda(["Feirão da Apae a partir de R$ 5", "Abriu um café novo no Centro"], [8],
                                      editor={"Feirão da Apae a partir de R$ 5": {"publica": False, "falta": ["local", "horário"]}})
        self.assertEqual((h, n), (["Abriu um café novo no Centro"], 2))
    def test_usa_legenda_melhorada(self):
        nova = "Abriu um café novo no Centro ☕\n\nÉ uma cafeteria com padaria própria, na Rua Paraná, aberta de segunda a sábado."
        h, n, ig = PostInteiro().roda(["Abriu um café novo no Centro"], [8], editor={"Abriu um café novo no Centro": {"publica": True, "falta": [], "legenda": nova}})
        self.assertIn("padaria própria", ig.post_image.call_args[0][1])
    def test_corrige_titulo(self):
        h, n, ig = PostInteiro().roda(["Cascavel acordou sem água"], [8], editor={"Cascavel acordou sem água": {"publica": True, "falta": [], "titulo": "Bairros ficaram *sem água* no sábado"}})
        self.assertEqual(h, ["Bairros ficaram *sem água* no sábado"])
    def test_persona_nao_manda_mais_enrolar(self):
        import writer
        self.assertNotIn('faltar algo importante, "mais detalhes em breve"', writer.PERSONA)


class Reserva(unittest.TestCase):
    def test_escolhe_o_que_vence_primeiro(self):
        import main as m
        t = Path(tempfile.mkdtemp()); d = t / "config" / "reserva"; d.mkdir(parents=True)
        (d / "a.json").write_text('{"valido_ate": "2027-01-20"}'); (d / "b.json").write_text('{"valido_de": "2026-12-27", "valido_ate": "2027-01-10"}')
        (d / "sem_data.json").write_text('{"titulo": "x"}')
        self.assertEqual(m._reserva(t, "2026-12-26").name, "a.json"); self.assertEqual(m._reserva(t, "2026-12-28").name, "b.json")
        self.assertIsNone(m._reserva(t, "2027-02-01"))
    def test_dia_fraco_publica_a_reserva(self):
        import main as m, news, writer
        f = Path("ipva.json")
        with mock.patch.multiple(m, collect=mock.Mock(return_value=[{"key": "a"}]), mark_seen=mock.DEFAULT, load_cfg=mock.Mock(return_value={}), _lista_pendente=mock.Mock(return_value=False),
                _combustivel_pendente=mock.Mock(return_value=False), _chuva_pendente=mock.Mock(return_value=False), _posts_hoje=mock.Mock(return_value=1), _postou_ha_pouco=mock.Mock(return_value=False),
                _reserva=mock.Mock(return_value=f), DRY=False, cmd_pronto=mock.DEFAULT) as ms, mock.patch.object(writer, "pick_and_write", return_value=None), mock.patch.object(news, "ja_circulou", return_value=[]):
            m.cmd_post()
        ms["cmd_pronto"].assert_called_once_with(f)


class Prioridade(unittest.TestCase):
    def test_assunto_grande_vem_antes_do_bo(self):
        import news
        T = ["Homem é preso após ameaçar familiares", "Motociclista fica ferido no Centro", "Moradores reclamam de falta de água na região Norte",
             "Falta de água persiste em Cascavel no Natal", "CGN segue recebendo relatos de falta de água", "Sanepar explica falta de água em Cascavel",
             "Concurso de Cascavel tem salário de R$ 27 mil"]
        r = news.prioriza([{"title": t, "summary": "", "source": "x"} for t in T])
        self.assertIn("água", r[0]["title"]); self.assertEqual(r[0]["materias"], 4)
        self.assertEqual(sum("água" in i["title"] for i in r), 3); self.assertIn("Concurso", r[3]["title"])
        self.assertIn("preso", " ".join(i["title"] for i in r[4:]))


class CapasReel(unittest.TestCase):
    def test_revezam_e_escapam(self):
        import art
        ev = [{"nome": f"Rolê <{i}>", "data": f"2027-01-{29 + i % 3}", "hora": "20h", "img": "x.jpg"} for i in range(6)]
        m, l = art.capa_reel_mosaico("Rolê *bom*", "29 a 31/01", ev), art.capa_reel_lista("Rolê *bom*", "29 a 31/01", ev, "x.jpg")
        self.assertIn("e mais 3", m); self.assertIn("e mais 1 no vídeo", l); self.assertNotIn("Rolê <0>", m + l); self.assertIn("SEX 29", l)
    def test_reserva_rascunho_nao_sai(self):
        import main as m
        t = Path(tempfile.mkdtemp()); d = t / "config" / "reserva"; d.mkdir(parents=True)
        (d / "a.json").write_text('{"valido_ate": "2027-01-20", "rascunho": true}')
        self.assertIsNone(m._reserva(t, "2026-12-28"))


class TempoVirada(unittest.TestCase):
    def test_pergunta_da_virada(self):
        import art, main as m, news, weather, writer, foto_ia
        dias = [{"data": f"2026-12-{27 + i}", "dia": x, "ddmm": f"{27 + i}/12", "mm": 2.0, "prob": 50, "max": 29, "min": 20, "desc": "trovoadas", "codigo": 95} for i, x in enumerate(["DOM", "SEG", "TER", "QUA", "QUI"])]
        pv = mock.Mock()
        with mock.patch.object(weather, "semana", return_value={"passados": [], "proximos": dias}), mock.patch.object(weather, "noite", return_value={"prob": 75, "mm": 6, "temp": 22}), \
             mock.patch.object(news, "stock_photos", return_value=[]), mock.patch.object(news, "fotos_tempo", return_value=[]), mock.patch.object(foto_ia, "ilustrativa", return_value=(None, "")), \
             mock.patch.object(art, "shoot", return_value=[]), mock.patch.multiple(m, DRY=True, _preview=pv, load_cfg=mock.Mock(return_value={"perfil": {"hashtags_fixas": []}})):
            self.assertTrue(m.cmd_chuva())
        leg = pv.call_args[0][1]
        self.assertIn("Vai chover na virada em Cascavel? Tudo indica que sim", leg); self.assertIn("75% de chance de chuva das 20h às 2h, com uns 6 mm", leg); self.assertIn("Vai virar o ano onde?", leg)


class NoticiaDeOntem(unittest.TestCase):
    def test_so_volta_o_que_ainda_vale(self):
        import news
        V = lambda t, v=True: {"title": t, "summary": "", "source": "x", "velha": v}
        r = [i["title"] for i in news.prioriza([V("Falta de água no Floresta"), V("Moradores cobram falta de água"), V("Falta de água segue hoje", False),
             V("Homem é preso no Centro"), V("Prefeito visita obra de ponte"), V("Concurso da Prefeitura tem 10 vagas")])]
        self.assertEqual(r[0], "Falta de água segue hoje"); self.assertEqual(len(r), 4)
        self.assertIn("Concurso da Prefeitura tem 10 vagas", r); self.assertNotIn("Homem é preso no Centro", r)


class Pesquisa(unittest.TestCase):
    def test_limite_e_texto(self):
        import writer
        msg = mock.Mock(content=[mock.Mock(type="text", text="Bairros: Floresta e Interlagos (Catve, 26/12). " * 4)])
        with mock.patch.object(writer, "_create", return_value=msg) as c, mock.patch.object(writer, "load_cfg", return_value={"ia": {"pesquisas_por_dia": 4}}):
            with mock.patch.object(writer, "_pesquisas_hoje", return_value=0): self.assertIn("Floresta", writer.pesquisar("Sem *água*", ["bairros"]))
            with mock.patch.object(writer, "_pesquisas_hoje", return_value=4): self.assertEqual(writer.pesquisar("Sem água", ["bairros"]), "")
        self.assertEqual(c.call_count, 1)


class BancoFotos(unittest.TestCase):
    def test_tema_certo(self):
        import news
        p = Path(tempfile.mkdtemp())
        for n in ("agua-1", "policia-1", "samu-1", "cidade-1", "obra-1"): (p / f"{n}.jpg").write_bytes(b"x")
        t = lambda s: (news.banco_fotos(s, p) or [("nada", "")])[0][0].split("/")[-1]
        self.assertEqual(t("Bairros sem água no Natal"), "agua-1.jpg"); self.assertEqual(t("Homem é preso pela PM"), "policia-1.jpg")
        self.assertEqual(t("Recape fecha a Avenida Brasil"), "obra-1.jpg"); self.assertEqual(t("Prefeitura muda atendimento"), "cidade-1.jpg")
        self.assertEqual(t("Batida entre carros no Neva"), "samu-1.jpg")


class NotaCortada(unittest.TestCase):
    def test_aproveita_a_nota(self):
        import writer
        p = Path(tempfile.mkdtemp()) / "a.png"; p.write_bytes(b"x")
        for txt, nota in (('{"nota": 4.5, "foto_combina": true, "problemas": ["corta', 4.5), ("nada disso", 7)):
            with mock.patch.object(writer, "_create", return_value=mock.Mock(content=[mock.Mock(type="text", text=txt)])), mock.patch.object(writer, "load_cfg", return_value={}):
                self.assertEqual(writer.revisar_arte(p, "x", True)["nota"], nota)


class AprovacaoTelegram(unittest.TestCase):
    def test_comandos(self):
        import radar, tempfile
        raiz = Path(tempfile.mkdtemp()); (raiz / "config" / "reserva").mkdir(parents=True)
        ate = (datetime.now(B) + timedelta(days=3)).strftime("%Y-%m-%d")
        for n in ("agua", "shows"):
            (raiz / "config" / "reserva" / f"{n}.json").write_text(json.dumps({"rascunho": True, "titulo": n, "valido_ate": ate, "slides": ["u"], "legenda": "L"}))
        ler = lambda n: json.loads((raiz / "config" / "reserva" / f"{n}.json").read_text())
        with mock.patch.object(radar, "ROOT", raiz), mock.patch.object(radar, "RESERVA", raiz / "config" / "reserva"), \
             mock.patch.object(radar, "send") as s, mock.patch.object(radar, "tg"):
            self.assertTrue(radar.comando_reserva("Libera água")); self.assertFalse(ler("agua")["rascunho"]); self.assertTrue(ler("shows")["rascunho"])
            self.assertTrue(radar.comando_reserva("segura agua")); self.assertTrue(ler("agua")["rascunho"])
            self.assertTrue(radar.comando_reserva("ver shows")); self.assertTrue(ler("shows")["rascunho"])
            self.assertTrue(radar.comando_reserva("posta shows"))
            self.assertFalse((raiz / "config" / "reserva" / "shows.json").exists())
            d = json.loads((raiz / "config" / "fila" / "shows.json").read_text()); self.assertIn("publicar_em", d); self.assertFalse(d["rascunho"])
            self.assertFalse(radar.comando_reserva("Posta sobre o buraco da rua Paraná"))
            self.assertFalse(radar.comando_reserva("Caiu uma árvore na Brasil"))


class TemaParceiro(unittest.TestCase):
    def test_cor_do_parceiro_sem_perder_o_guizo(self):
        import art, main, yaml
        fichas = yaml.safe_load((RAIZ / "config" / "parceiros_visual.yaml").read_text(encoding="utf-8"))
        for p, f in fichas.items():
            self.assertRegex(f["cor"], r"^#[0-9a-f]{6}$", p)
            for k in ("visto_em", "clima", "foto", "evitar"): self.assertTrue(f.get(k), (p, k))
        capa = art.cover_photo({"titulo": "Teste", "tipo": "EVENTO"}, "x.jpg", swipe=True)
        t = art.tema(capa, "@planetaparkoficial")
        self.assertIn("rgba(60,24,133,", t); self.assertIn(art.Y, t); self.assertIn("guizo", t)
        self.assertEqual(capa, art.tema(capa, "naoexiste")); self.assertEqual(art.cta(), art.tema(art.cta(), "planetaparkoficial"))
        d = {"tipo": "EVENTO", "titulo": "Noite no Hooligans", "legenda": "", "marcar": ["@HooligansRock"]}
        self.assertEqual("hooligansrock", main._perfil_da_colab(d, [], {}))
        self.assertEqual("", main._perfil_da_colab({**d, "tipo": "POLICIA"}, [], {}))


class RespostaConferida(unittest.TestCase):
    def test_pergunta_sobre_evento(self):
        import main, writer
        f = lambda t, mid="18030258320946281", hoje="2026-12-28": main._resposta_conferida(mid, t, 0, hoje)
        for t in ("Falaram q foi cancelado, é vdd?", "Vai ter mesmo?", "ainda vai ter o show?"):
            self.assertTrue(f(t)[0]); self.assertEqual((None, True), f(t, "outro")); self.assertEqual((None, True), f(t, hoje="2026-12-29"))
        for t in ("Quero comprar 3 ingressos", "Que legal!", "vai ter comida vegana?"):
            self.assertEqual((None, False), f(t, "outro"))
        evs = [{"nome": "MC Livinho no Tuiuti"}, {"nome": "Feira do Teatro"}]
        writer.aplica_fichas(evs); self.assertEqual(["Feira do Teatro"], [e["nome"] for e in evs])


class ReelDaAgenda(unittest.TestCase):
    def test_cartaz_velho_capa_e_hora(self):
        import reel
        self.assertTrue(reel.cartaz_de_outra_data("04/12", "SEG 28")); self.assertTrue(reel.cartaz_de_outra_data("04/12", "SEG 28/12"))
        self.assertFalse(reel.cartaz_de_outra_data("28/12", "SEG 28")); self.assertFalse(reel.cartaz_de_outra_data("04/12", "SEX 4 e SÁB 5"))
        self.assertFalse(reel.cartaz_de_outra_data(None, "SEG 28"))
        evs = [{"nome": "Open Caipirinha", "cheia": True}, {"nome": "MC Livinho - Tour", "cheia": True}]
        self.assertEqual(reel.foto_do_gancho("*MC Livinho* toca segunda", evs)["nome"], "MC Livinho - Tour")
        self.assertIsNone(reel.foto_do_gancho("O fds tá recheado", evs))
        self.assertEqual(revisor.acerta_horas("🔹 16h às 20h, Open X — Bar", [{"nome": "Open X", "hora": "16h"}]), "🔹 16h às 20h, Open X — Bar")
        l = "🗓 DOM 27\n🔹 Ressaca Natalina — 500\n🔹 16h, Open Caipirinha (R$ 70) — Bar\n🔹 20h, Show X — Y"
        self.assertEqual(revisor.acerta_horas(l, [{"nome": "Ressaca Natalina", "hora": "22h"}, {"nome": "Open Caipirinha", "hora": "16h"}, {"nome": "Show X", "hora": "21h30"}]),
                         "🗓 DOM 27\n🔹 22h, Ressaca Natalina — 500\n🔹 16h, Open Caipirinha (R$ 70) — Bar\n🔹 21h30, Show X — Y")


class AlertaInmet(unittest.TestCase):
    AV = lambda self, **k: dict({"id": 56870, "descricao": "Tempestade", "severidade": "Perigo", "id_severidade": 7, "data_inicio": "2026-12-27T00:00:00.000Z",
          "hora_inicio": "11:00", "data_fim": "2026-12-27T00:00:00.000Z", "hora_fim": "23:59", "municipios": "Cascavel - PR (4104808)",
          "riscos": ["Chuva entre 30 e 60 mm/h ou 50 e 100 mm/dia, ventos intensos (60-100 km/h), e queda de granizo. Risco de corte de energia elétrica, queda de árvores e de alagamentos."]}, **k)
    def test_le_e_escreve(self):
        import main as m, weather
        ag = datetime(2026, 12, 27, 8, 10, tzinfo=B)
        am = self.AV(id=1, id_severidade=6)
        a = weather.le_aviso({"hoje": [am, self.AV()], "futuro": []}, ag)
        self.assertEqual((a["id"], a["cor"], a["vento"], a["mm"], a["granizo"], a["quando"]), ("56870", "laranja", ("60", "100"), ("50", "100"), True, "das 11h até a meia-noite"))
        self.assertEqual(weather.le_aviso({"hoje": [self.AV()]}, ag.replace(hour=15))["quando"], "até a meia-noite")
        self.assertIsNone(weather.le_aviso({"hoje": [am]}, ag))                                             # amarelo não vira post
        self.assertIsNone(weather.le_aviso({"hoje": [self.AV(municipios="Cascavel - CE (2303501)")]}, ag))  # a outra Cascavel
        self.assertIsNone(weather.le_aviso({"futuro": [self.AV(data_inicio="2026-12-28", data_fim="2026-12-28")]}, ag))
        self.assertEqual(weather.le_aviso({"hoje": [self.AV(hora_fim="18:00")]}, ag)["quando"], "das 11h até 18h")
        d, leg = m._textos_alerta(a, ag)
        self.assertIn("100 km/h", d["titulo"]); self.assertIn("domingo, 27/12", leg); self.assertIn("de 50 a 100 mm no dia", leg)
        ja = [{"modo": "alerta", "nivel": 7, "quando": (datetime.now(B) - timedelta(days=1)).strftime("%Y%m%d-%H%M")}]
        self.assertFalse(m._alerta_pendente(a, ja)); self.assertTrue(m._alerta_pendente(dict(a, nivel=8), ja)); self.assertTrue(m._alerta_pendente(a, []))


class PlantaoAcordado(Pasta):
    def ultima(self, q): (self.r / "state" / "plantao.json").write_text(json.dumps({"ultima": q.isoformat()}))
    def test_chama_quando_passa_do_tempo(self):
        self.feito("clima", "post_manha", "destaque")
        self.assertIsNone(fiscal.atrasado(self.r, QUI(14)))  # sem registro: não chama
        self.ultima(QUI(13, 30)); self.assertIsNone(fiscal.atrasado(self.r, QUI(14)))
        self.assertEqual(fiscal.espera(self.r, QUI(14)), 605)
        self.assertEqual(fiscal.atrasado(self.r, QUI(14, 11)), ("plantao", "plantao"))
    def test_post_vem_antes_do_plantao(self):
        self.ultima(QUI(8)); self.feito("clima")
        self.assertEqual(fiscal.atrasado(self.r, QUI(9)), ("post", "post_manha"))
    def test_sem_acesso_segura_os_posts(self):
        self.feito("clima"); (self.r / "state" / "acesso.json").write_text('{"caiu": "2026-12-24T01:44"}')
        self.assertIsNone(fiscal.atrasado(self.r, QUI(9)))  # o post está atrasado, mas não adianta tentar
        self.ultima(QUI(8)); self.assertEqual(fiscal.atrasado(self.r, QUI(9)), ("plantao", "plantao"))
        (self.r / "state" / "acesso.json").write_text("{}"); self.assertEqual(fiscal.atrasado(self.r, QUI(9)), ("post", "post_manha"))
    def test_registro_antigo_sem_hora_esta_devendo(self):
        (self.r / "state" / "plantao.json").write_text('{"vistos": ["a"]}'); self.assertEqual(fiscal.falta_plantao(self.r, QUI(9)), 0)
    def test_noite_nao_chama(self):
        self.ultima(QUI(8)); self.assertIsNone(fiscal.falta_plantao(self.r, QUI(6, 59))); self.assertIsNone(fiscal.falta_plantao(self.r, QUI(23, 30)))


class PlantaoCerto(unittest.TestCase):
    def roda(self, resposta, parado_h=6, posta=False, itens=None, posts=1, fila=0):
        import main, writer
        agora = datetime.now(B); n = [posts]; cham = {}
        st = {"vistos": [], "dia": agora.strftime("%Y-%m-%d"), "hoje": 0, "ultima": (agora - timedelta(hours=parado_h)).isoformat()}
        def post(**k):
            cham["post"] = k
            if posta: n[0] += 1
        itens = itens or [{"key": "a", "title": "Show é cancelado em Cascavel", "summary": "", "source": "x"}]
        with mock.patch.object(main, "_silencio", return_value=False), mock.patch.object(main, "DRY", False), mock.patch.object(main, "_agendados"), \
             mock.patch.object(main, "_feed_fechado", return_value=False), mock.patch.object(main, "cmd_alerta", return_value=False), \
             mock.patch.object(main, "_load", side_effect=lambda p, d: st if p == main.PLANTAO else d), mock.patch.object(main, "_save"), mock.patch.object(main, "_git"), \
             mock.patch.object(main, "_avisos_oficiais", return_value=[]), mock.patch.object(main, "_posts_hoje", side_effect=lambda *a: n[0]), \
             mock.patch.object(main, "_fila_de_hoje", return_value=fila), mock.patch.object(main, "cmd_post", side_effect=post), \
             mock.patch.object(main, "collect", side_effect=lambda max_age_h: cham.update(janela=max_age_h) or itens), \
             mock.patch.object(writer, "plantao", side_effect=lambda i, h, leve=True: cham.update(ia=len(i)) or resposta):
            main.cmd_plantao()
        return st, cham
    U = {"urgente": True, "categoria": "aviso", "modo": "novo", "indices": [0]}
    def test_janela_cobre_o_buraco(self):
        self.assertAlmostEqual(self.roda({"urgente": False}, 6)[1]["janela"], 7, places=1)
        self.assertEqual(self.roda({"urgente": False}, 0.6)[1]["janela"], 4); self.assertEqual(self.roda({"urgente": False}, 40)[1]["janela"], 14)
    def test_vaga_so_gasta_se_saiu(self):
        st, c = self.roda(self.U); self.assertIn("post", c); self.assertEqual(st["hoje"], 0)
        self.assertEqual(self.roda(self.U, posta=True)[0]["hoje"], 1)
    def test_novidade_respeita_o_dia_cheio(self):
        N = dict(self.U, categoria="novidade")
        self.assertNotIn("post", self.roda(N, posts=2, fila=2)[1]); self.assertIn("post", self.roda(N, posts=1, fila=1)[1])
        self.assertIn("post", self.roda(self.U, posts=3, fila=2)[1])
    def test_noticia_comum_nao_paga_ia(self):
        self.assertNotIn("ia", self.roda(self.U, itens=[{"key": "b", "title": "Vereador recebe homenagem em Cascavel", "summary": "", "source": "x"}])[1])
    def test_casa_so_entra_se_mudou(self):
        import main, radar
        h = datetime.now(B); d = h.strftime("%Y-%m-%d"); ts = (h - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S%z")
        posts = {"casa": ["Hoje tem festa", "Comunicado: o show de hoje foi adiado"], "transitar_cascavel": ["Rua interditada"]}
        disc = lambda p: {"media": {"data": [{"caption": t, "timestamp": ts, "permalink": f"https://i/{p}/{i}"} for i, t in enumerate(posts[p])]}}
        with mock.patch.object(main, "load_cfg", return_value={"plantao_perfis": ["transitar_cascavel"]}), mock.patch.object(main, "_perfis_da_vez", return_value=[]), mock.patch.object(radar, "_discovery", side_effect=disc), \
             mock.patch.object(main, "_load", side_effect=lambda p, x: {"eventos": [{"data": d, "perfil": "casa"}]} if "eventos_auto" in str(p) else x):
            r = main._avisos_oficiais(4)
        self.assertEqual([x["texto"] for x in r], ["Rua interditada", "Comunicado: o show de hoje foi adiado"])


class PlantaoNaoFicaFeito(unittest.TestCase):
    def test_slot(self):
        import main
        self.assertEqual([main._slot_do_diario(x) for x in ("plantao", "post_manha", "fila:x", "")], ["", "post_manha", "fila:x", ""])


class Faixa(unittest.TestCase):
    def test_palavra(self):
        import art
        P = {"*Seis bairros* sem água até as 20h": "SEM ÁGUA", "Falta de luz no Interlagos": "SEM LUZ", "Show foi *cancelado*": "CANCELADO", "Festa adiada para janeiro": "ADIADA",
             "Rua Paraná interditada até sexta": "INTERDITADA", "Golpe do Pix circula na cidade": "GOLPE", "Água volta no Floresta": "", "Show não foi cancelado": "",
             "Ficou 24 horas sem água? Tem desconto na conta": "", "Obra não vai ter rua interditada": "", "Pode ter temporal na virada": "", "Zoológico ganha tucanos": ""}
        for t, f in P.items(): self.assertEqual(art.palavra_faixa(t), f, t)
    def test_capa_usa_a_faixa(self):
        import art
        # 31/12: a faixa atravessada ficou só para cancelado/adiado; nos outros a palavra é a manchete gigante
        d = {"titulo": "Show do sábado foi cancelado", "tipo": "ALERTA", "faixa": "CANCELADO"}
        self.assertIn("rotate(-6deg)", art.cover_photo(d, "x.jpg")); self.assertNotIn("rotate(-6deg)", art.cover_photo({**d, "faixa": ""}, "x.jpg"))
        self.assertNotIn("rotate(-6deg)", art.cover_photo({"titulo": "Bairros sem água", "tipo": "ALERTA", "faixa": "SEM ÁGUA"}, "x.jpg"))
    def test_titulo_nao_repete_a_palavra(self):
        import art
        P = {"*Sem água* no Presidente perto da virada": "No Presidente perto da virada", "Presidente fica sem água nesta quarta": "Presidente, nesta quarta",
             "Onze bairros sem luz depois do temporal": "Onze bairros, depois do temporal", "Rua Paraná *interditada* até domingo": "Rua Paraná até domingo",
             "BR-277 está bloqueada nos dois sentidos": "BR-277 nos dois sentidos", "Bairros sem água": "", "Granizo atinge Cascavel nesta tarde": "Granizo atinge Cascavel nesta tarde"}
        for t, f in P.items(): self.assertEqual(art.titulo_sem_palavra(t, art.palavra_faixa(t)), f, t)
        c = art.cover_aviso({"titulo": "Bairros sem água", "faixa": "SEM ÁGUA", "onde": "Floresta e Interlagos"}, "x.jpg")
        self.assertIn("Floresta e Interlagos", c); self.assertEqual(c.upper().count("SEM ÁGUA"), 1)


class SegundaOpiniao(unittest.TestCase):
    def test_agua_ganha_segunda_opiniao(self):
        import main, writer
        chamadas = []
        def ia(i, h, leve=True):
            chamadas.append(leve); return {"urgente": False} if leve else {"urgente": True, "categoria": "aviso", "modo": "novo", "indices": [0]}
        agora = datetime.now(B); st = {"vistos": [], "dia": agora.strftime("%Y-%m-%d"), "hoje": 0, "ultima": agora.isoformat()}; post = mock.Mock()
        itens = [{"key": "z", "title": "Prefeitura inaugura praça", "summary": "", "source": "x"}, {"key": "a", "title": "Moradores enfrentam novo desabastecimento", "summary": "", "source": "x"}]
        with mock.patch.object(main, "_silencio", return_value=False), mock.patch.object(main, "DRY", False), mock.patch.object(main, "_agendados"), \
             mock.patch.object(main, "_feed_fechado", return_value=False), mock.patch.object(main, "cmd_alerta", return_value=False), \
             mock.patch.object(main, "_load", side_effect=lambda p, d: st if p == main.PLANTAO else d), mock.patch.object(main, "_save"), mock.patch.object(main, "_git"), \
             mock.patch.object(main, "_avisos_oficiais", return_value=[]), mock.patch.object(main, "_posts_hoje", return_value=1), mock.patch.object(main, "cmd_post", post), \
             mock.patch.object(main, "collect", return_value=itens), mock.patch.object(writer, "plantao", side_effect=ia):
            main.cmd_plantao()
        self.assertEqual(chamadas, [True, False]); self.assertEqual([i["key"] for i in post.call_args.kwargs["itens_forcados"]], ["a"])


class Acesso(unittest.TestCase):
    def roda(self, erro, caiu):
        import instagram, main
        ig = mock.Mock(user="1"); ig._get.side_effect = erro and RuntimeError(erro)
        with mock.patch.object(instagram, "IG", return_value=ig), mock.patch.object(main, "_load", return_value={"caiu": "x"} if caiu else {}), \
             mock.patch.object(main, "_save") as sv, mock.patch.object(main, "_git"), mock.patch.object(main, "_alerta_falha") as al:
            return main._acesso_ok(), sv.call_count, al.call_count
    def test_estados(self):
        T = 'IG 1: 400 {"error":{"code":190}}'
        self.assertEqual(self.roda(T, False), (False, 1, 1)); self.assertEqual(self.roda(T, True), (False, 0, 1))
        self.assertEqual(self.roda(None, True), (True, 1, 0)); self.assertEqual(self.roda(None, False), (True, 0, 0))
        self.assertEqual(self.roda("timeout", False), (True, 0, 0))  # internet ruim não é token caído


class PerfisEmRodizio(unittest.TestCase):
    def test_passa_por_todos_e_poucos_por_vez(self):
        import main, yaml
        todos = {p for v in yaml.safe_load((RAIZ / "config" / "perfis.yaml").read_text(encoding="utf-8")).values() for p in v}
        vistos = set()
        for v in range(40):
            with mock.patch.object(main, "_load", return_value={"vez": v}), mock.patch.object(main, "_save"):
                l = main._perfis_da_vez()
            self.assertLessEqual(len(l), 14); vistos |= {p for p, _, _ in l}
        self.assertEqual(vistos, todos)
    def test_token_caido_avisa_o_dono(self):
        import main, radar
        with mock.patch.object(main, "load_cfg", return_value={"plantao_perfis": ["a", "b"]}), mock.patch.object(main, "_perfis_da_vez", return_value=[]), \
             mock.patch.object(main, "_load", side_effect=lambda p, d: d), mock.patch.object(main, "_alerta_falha") as al, \
             mock.patch.object(radar, "_discovery", side_effect=RuntimeError('IG x: 400 {"error":{"code":190}}')) as d:
            self.assertEqual(main._avisos_oficiais(4), [])
        al.assert_called_once(); self.assertEqual(d.call_count, 1)  # para no primeiro erro, não insiste


class Canais(unittest.TestCase):
    def test_titulos_ignora_menu_e_curto(self):
        import canais
        h = '<a href="/a">Sanepar avisa: falta água em dez bairros hoje</a><a href="/b">Leia mais sobre este assunto no portal</a><a href="/c">Contato</a>'
        self.assertEqual(canais.titulos(h, "https://x.br"), [("Sanepar avisa: falta água em dez bairros hoje", "https://x.br/a")])
    def test_pagina_so_avisa_o_novo(self):
        import canais
        R = lambda h: mock.Mock(text=h, url="https://x.br")
        a, b = '<a href="/a">Câmara aprova projeto da nova ciclovia hoje</a>', '<a href="/b">Rua Paraná fica interditada nesta terça-feira</a>'
        with mock.patch.object(canais, "_get", return_value=R(a)):
            n, m = canais.le_pagina({"url": "u"}, None)
        self.assertEqual(n, [])
        with mock.patch.object(canais, "_get", return_value=R(a + b)):
            n, _ = canais.le_pagina({"url": "u"}, m)
        self.assertEqual([x["title"] for x in n], ["Rua Paraná fica interditada nesta terça-feira"])
    def test_rodizio_do_google_passa_por_todos(self):
        import canais
        cs = [{"url": f"s{i}.br"} for i in range(150)]
        vistos = {c["url"] for v in range(3) for g in canais.grupos_google(cs, v) for c in g}
        self.assertEqual(len(vistos), 150)
    def test_coleta_filtra_e_aguenta_falha(self):
        import canais
        cs = [{"nome": "A", "url": "a", "tipo": "rss"}, {"nome": "Câmara", "url": "c", "tipo": "rss", "local": True}, {"nome": "Ruim", "url": "r", "tipo": "rss"}]
        it = {"a": ["Temporal derruba árvores em Cascavel", "Prefeito de Fortaleza visita Cascavel no Ceará", "Chuva em Curitiba nesta terça-feira"], "c": ["Sessão vota orçamento da cidade"]}
        def rss(c):
            if c["nome"] == "Ruim": raise RuntimeError("respondeu 500")
            return [{"title": t, "summary": "", "link": "l", "ts": 1} for t in it[c["url"]]]
        with mock.patch.object(canais, "lista", return_value=cs), mock.patch.object(canais, "_json", return_value={}), mock.patch.object(canais, "le_rss", side_effect=rss):
            r = canais.coleta(gravar=False)
        self.assertEqual([(x["nome"], x["title"]) for x in r], [("A", "Temporal derruba árvores em Cascavel"), ("Câmara", "Sessão vota orçamento da cidade")])
    def test_config_sem_repetido(self):
        import canais
        cs = canais.lista()
        self.assertEqual(len({c["nome"] for c in cs}), len(cs)); self.assertEqual(len({c["url"] for c in cs}), len(cs))
        self.assertTrue(all(c["tipo"] in ("rss", "pagina", "google") for c in cs))


class ReelForaDaGrade(unittest.TestCase):
    def test_so_na_aba_reels(self):  # 29/12: o dono não quer reel na grade principal
        for f in ("instagram.py", "ig_audio.py"):
            t = (Path(__file__).resolve().parents[1] / "src" / f).read_text(encoding="utf-8")
            self.assertIn('share_to_feed="false"', t); self.assertNotIn('share_to_feed="true"', t)


class ReelDeServico(unittest.TestCase):
    def test_roteiro_nao_inventa_numero(self):
        import writer
        base = {"gancho": "Ponte abre em março", "destaque": "março", "titulo": "Anota", "fim": "Manda", "legenda": "Oi",
                "itens": [{"marca": "R$ 30 mi", "nome": "Custo"}, {"marca": "30%", "nome": "Já feito"}, {"marca": "Março", "nome": "Prazo"}]}
        with mock.patch.object(writer, "_ask", return_value=dict(base)):
            self.assertTrue(writer.roteiro_dica("Obra de R$ 30 milhões", "30% pronta, abre em março", ""))
        ruim = dict(base, itens=base["itens"][:2] + [{"marca": "2029", "nome": "Prazo"}])
        with mock.patch.object(writer, "_ask", return_value=ruim):
            self.assertIsNone(writer.roteiro_dica("Obra de R$ 30 milhões", "30% pronta, abre em março", ""))
        with mock.patch.object(writer, "_ask", return_value={"skip": True}):
            self.assertIsNone(writer.roteiro_dica("a", "b", "c"))


class LocalEDescricao(unittest.TestCase):
    def test_local_e_volta_ao_normal(self):
        import instagram
        with mock.patch.dict(os.environ, {"IG_ACCESS_TOKEN": "IGx", "IG_USER_ID": "1"}):
            ig = instagram.IG(); ig.local = "99"
            env = []
            def envia(path, **d):
                env.append(d)
                if "location_id" in d: raise RuntimeError("Invalid location_id")
                return {"id": str(len(env))}
            with mock.patch.object(ig, "_envia", side_effect=envia), mock.patch.object(ig, "_publish", side_effect=lambda c: c):
                ig.post_carousel(["a", "b"], "Falta água em *Cascavel* 🚰 #x")
                self.assertTrue(all("location_id" not in d for d in env[:2]))
                self.assertIn("(Cascavel, Paraná)", env[0]["alt_text"]); self.assertNotIn("🚰", env[0]["alt_text"])
                self.assertIn("location_id", env[2]); self.assertNotIn("location_id", env[3]); self.assertEqual(ig.local, "")
                n = len(env); ig.post_story("s"); self.assertEqual({k for k in env[n]}, {"media_type", "image_url"})


class ClienteNoDirect(unittest.TestCase):
    def test_quem_quer_anunciar(self):
        import radar
        for t in ("Oi, quanto custa pra divulgar minha loja?", "Vocês fazem parceria?", "quero anunciar aqui", "Qual o valor do story?", "me passa os valores"):
            self.assertTrue(radar.quer_anunciar(t), t)
        for t in ("quanto custa o ingresso do Livinho?", "Qual o valor da entrada?", "Compre seguidores reais e baratos, parceria", "que horas abre o zoo?", "kkkk amei"):
            self.assertFalse(radar.quer_anunciar(t), t)
    def test_avisa_uma_vez(self):
        import radar
        agora = datetime.now(B).strftime("%Y-%m-%dT%H:%M:%S+0000")
        conv = [{"messages": {"data": [{"id": "z9", "message": "quero anunciar minha pizzaria", "from": {"username": "pizzaria"}, "created_time": (datetime.now(B) - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S%z")}]}}]
        velho = [{"messages": {"data": [{"id": "a", "message": "faz parceria?", "from": {"username": "loja"}, "created_time": (datetime.now(B) - timedelta(days=9)).strftime("%Y-%m-%dT%H:%M:%S%z")}]}}]
        self.assertEqual(radar._clientes_sem_resposta(velho, "dono", "guizocascavel")[0][0], "loja")
        velho[0]["messages"]["data"].append({"id": "b", "message": "oi!", "from": {"username": "guizocascavel"}, "created_time": datetime.now(B).strftime("%Y-%m-%dT%H:%M:%S%z")})
        self.assertEqual(radar._clientes_sem_resposta(velho, "dono", "guizocascavel"), [])
        st, env = {"pedidos_vistos": [], "clientes_revistos": True}, []
        with mock.patch.object(radar, "send", side_effect=env.append):
            radar._pedidos(conv, "dono", st, "guizocascavel"); radar._pedidos(conv, "dono", st, "guizocascavel")
        self.assertEqual(len(env), 2); self.assertIn("@pizzaria", env[0]); self.assertIn("9,90", env[1])
        self.assertNotIn("pizzaria", json.dumps(st))  # repositório público: nada do leitor fica gravado


class BancoDeLugares(unittest.TestCase):
    def test_lugar_certo(self):
        import re, yaml
        temas = yaml.safe_load((Path(__file__).resolve().parent.parent / "config" / "banco_fotos.yaml").read_text(encoding="utf-8"))
        acha = lambda t: next((x["tema"] for x in temas if re.search(x["termos"], t, re.I)), None)
        self.assertEqual(acha("Zoológico de Cascavel abre de terça a domingo"), "zoo")
        self.assertEqual(acha("Show na Igreja do Lago"), "igrejalago")
        self.assertEqual(acha("Corrida no Lago Municipal"), "lago")
        self.assertEqual(acha("Aeroporto de Cascavel terá voo novo"), "aeroporto")
        self.assertEqual(acha("Obra na Avenida Brasil"), "obra")


class CartazEFicha(unittest.TestCase):
    def test_regras(self):
        import metricas, reel, writer
        self.assertTrue(reel.cartaz_atrasado("04/12", "2026-12-28"))
        self.assertTrue(reel.cartaz_atrasado("28/12", "2027-01-02"))
        self.assertFalse(reel.cartaz_atrasado("28/12 a 03/01", "2027-01-02"))
        self.assertFalse(reel.cartaz_atrasado("28/12", "2026-12-28"))
        self.assertFalse(reel.cartaz_atrasado("", "2026-12-28"))
        self.assertFalse(metricas._sem_permissao('400 {"error":{"message":"(#100) does not support","code":100}}'))
        self.assertTrue(metricas._sem_permissao('400 {"error":{"message":"(#10) x","code":10}}'))
        e = writer.aplica_fichas([{"nome": "Show Rural 2027", "preco": "R$ 50"}, {"nome": "Outro", "preco": "R$ 5"}])
        self.assertEqual(e[1]["preco"], "R$ 5")


class ColabMedido(unittest.TestCase):
    def test_aceite(self):
        import metricas
        class IG:
            def _get(self, path, **k): return {"data": [{"username": "hooligansrock", "invite_status": "Accepted"}, {"username": "fccascavel", "invite_status": "Pending"}]}
        class Nao:
            def _get(self, path, **k): raise RuntimeError("400 access_token=abc")
        p, st = {}, {}
        metricas._colabs(IG(), st, "1", p)
        self.assertEqual(p["colabs"], {"hooligansrock": True, "fccascavel": False})
        self.assertEqual(metricas.quem_aceita({"posts": {"1": p, "2": p}}), {"hooligansrock": (2, 2), "fccascavel": (0, 2)})
        metricas._colabs(Nao(), st, "1", p); metricas._colabs(Nao(), st, "1", p)
        self.assertTrue(st["colab_pausa"]); self.assertNotIn("abc", st["colab_erro"])


class ColabAutomatico(unittest.TestCase):
    def test_parceiro(self):
        import main, yaml
        cfg = yaml.safe_load((Path(__file__).resolve().parent.parent / "config" / "settings.yaml").read_text(encoding="utf-8"))
        self.assertNotIn("cascavel_prefa", [p["perfil"] for p in cfg["parceiros"]])  # 29/12: o dono não quer colab com a Prefeitura
        d = {"titulo": "*Carreta da Alegria* volta a Cascavel", "tipo": "NOVIDADE", "legenda": "Passeio à noite"}
        self.assertEqual(main._parceiro(d, [], cfg), "carretadaalegriaofc")
        rec = [{"quando": datetime.now(B).strftime("%Y%m%d-%H%M"), "convites": ["carretadaalegriaofc"]}]
        self.assertEqual(main._parceiro(d, rec, cfg), "")
        self.assertEqual(main._parceiro({"titulo": "Acidente com a Carreta da Alegria deixa feridos", "tipo": "CIDADE"}, [], cfg), "")
        self.assertEqual(main._parceiro({"titulo": "Ônibus bate no Centro", "tipo": "POLICIA"}, [], cfg), "")
        self.assertEqual(main._parceiro({"titulo": "Ônibus novos chegam a Cascavel", "tipo": "CIDADE"}, [], cfg), "transitar_cascavel")


class CedeAVez(unittest.TestCase):
    def test_fila_perto(self):
        import main
        with tempfile.TemporaryDirectory() as t:
            raiz = Path(t); (raiz / "config" / "fila").mkdir(parents=True)
            poe = lambda n, d: (raiz / "config" / "fila" / n).write_text(json.dumps(d))
            poe("a.json", {"titulo": "Virada", "slides": ["x"], "publicar_em": "2026-12-29T12:00"})
            poe("b.json", {"titulo": "Reel", "so_reel": True, "publicar_em": "2026-12-29T19:00"})
            as_ = lambda h, m: datetime(2026, 12, 29, h, m, tzinfo=B)
            self.assertIn("Virada", main._cede_pra_fila(agora=as_(11, 40), raiz=raiz, hist=[]))
            self.assertEqual("", main._cede_pra_fila(agora=as_(8, 10), raiz=raiz, hist=[]))
            self.assertEqual(["Virada", "Reel"], main._titulos_da_fila(agora=as_(8, 0), raiz=raiz))
            self.assertEqual([], main._titulos_da_fila(agora=as_(8, 0) - timedelta(days=15), raiz=raiz))
            (raiz / "config" / "fila" / "a.json").unlink()
            self.assertEqual("", main._cede_pra_fila(agora=as_(17, 20), raiz=raiz, hist=[]))
            saiu = [{"titulo": "Virada", "capa": "pronta", "quando": "20261229-1505"}]
            self.assertIn("Virada", main._cede_pra_fila(agora=as_(13, 0), raiz=raiz, hist=saiu))
            self.assertEqual("", main._cede_pra_fila(agora=as_(17, 20), raiz=raiz, hist=saiu))


class QuadroFixo(unittest.TestCase):
    def test_vagas_no_topo(self):
        import news
        I = lambda t, s="": {"title": t, "summary": s}
        its = [I("Bar novo abre no Centro de Cascavel"), I("Vagas de emprego em Cascavel: Agência do Trabalhador oferece 1.602 oportunidades"), I("Toledo tem 900 vagas de emprego")]
        out = news.marca_quadros([dict(i) for i in its], hist=[])
        self.assertIn("1.602", out[0]["title"]); self.assertEqual(sum(bool(i.get("quadro")) for i in out), 1)
        rec = [{"titulo": "*1.602 vagas* de emprego em Cascavel", "quando": (datetime.now(B) - timedelta(days=2)).strftime("%Y%m%d-%H%M")}]
        self.assertFalse(any(i.get("quadro") for i in news.marca_quadros([dict(i) for i in its], hist=rec)))


class SaldoEEventos(unittest.TestCase):
    def test_aviso_de_saldo(self):
        import main as m
        uso = {f"2026-12-{d}": {"pauta": {"chamadas": 5, "entrada": 200000, "saida": 10000}} for d in range(24, 29)}  # US$ 0,50 por dia
        ia = {"saldo_usd": 5.0, "saldo_em": "2026-12-24"}
        self.assertEqual(m._aviso_saldo(uso, ia, "2026-12-28"), "")
        self.assertIn("deve acabar em 1 dia", m._aviso_saldo(uso, dict(ia, saldo_usd=3.2), "2026-12-28"))
    def test_reconfere_so_o_que_vem_ai(self):
        import main as m, writer
        d = datetime.now(B)
        H = lambda t, dias: {"titulo": t, "tipo": "EVENTO", "reel": {"quando": (d + timedelta(days=dias)).strftime("%d/%m, às 20h")}}
        with mock.patch.object(m, "_load", return_value=[H("Longe", 20), H("Show Perto", 2), H("Passou", -3)]), mock.patch.object(m, "_avisa") as av, \
             mock.patch.object(writer, "evento_mudou", return_value="Adiado para 30/01 (Ingresso Nacional)") as em:
            m._reconfere_eventos()
        self.assertEqual(em.call_count, 1); self.assertIn("Show Perto", av.call_args[0][0])


class Direct(unittest.TestCase):
    def test_nao_grava_texto_nem_nome(self):
        import radar, writer
        agora = datetime.now(B).strftime("%Y-%m-%dT%H:%M:%S%z")
        conv = [{"messages": {"data": [{"id": "m1", "from": {"username": "leitora"}, "message": "Posta opções pra virada", "created_time": agora}]}}]
        st = {}; enviados = []
        with mock.patch.object(radar, "send", side_effect=lambda t, **k: enviados.append(t)), \
             mock.patch.object(writer, "pedidos_no_direct", return_value=[{"i": 0, "tema": "festas da virada"}]):
            radar._pedidos(conv, "dono", st, "guizocascavel"); self.assertEqual(enviados, [])  # 1ª vez só memoriza
            st["pedidos_vistos"] = []
            radar._pedidos(conv, "dono", st, "guizocascavel"); self.assertEqual(len(enviados), 1)
            radar._pedidos(conv, "dono", st, "guizocascavel"); self.assertEqual(len(enviados), 1)
        self.assertNotIn("leitora", json.dumps(st)); self.assertNotIn("virada", json.dumps(st))


class CapaDoAlerta(unittest.TestCase):
    def test_palavra_gigante_no_alerta_oficial(self):
        import main, art
        a = {"tipo": "Tempestade", "vento": ("60", "100"), "mm": ("50", "100"), "granizo": True}
        d = {"titulo": "Alerta de temporal hoje: vento de até *100 km/h*", "selo": "ALERTA LARANJA", "quando": "Das 11h às 23h", "tipo": "ALERTA"}
        c = art.cover_photo(main._capa_alerta(d, a), "x.jpg", swipe=True).replace("\xa0", " ")
        for t in (">TEMPORAL<", "Pode ter vento de até 100 km/h hoje", "ALERTA LARANJA", "Das 11h às 23h"): self.assertIn(t, c)
        self.assertEqual(main._capa_alerta(d, {**a, "tipo": "Onda de Calor"}), d)


class DestaqueDeEvento(unittest.TestCase):
    """31/12: a prévia repetiu as férias no Zoo, com arara de IA na capa e a cor da Secretaria de Cultura."""
    def test_repetido(self):
        import main
        ag = datetime(2026, 12, 31, 3, tzinfo=main.BRT)
        H = [{"titulo": "*Férias no Zoo* de Cascavel começa nesta terça", "quando": "20261221-1500"}, {"titulo": "Show do MC Livinho foi cancelado", "quando": "20261228-1436"},
             {"titulo": "*Rock New Year*: virada com open bar", "quando": "20261227-1648"}, {"titulo": "*Hooligans Rock Festival* tem 4 bandas no sábado", "quando": "20261210-1500"}]
        r = lambda t: main._assunto_repetido(t, H, agora=ag)
        self.assertTrue(r("Férias no *zoológico* de Cascavel é de graça"))
        for t in ("Funk 360º chega à 6ª edição no Bielle", "André Frateschi canta Legião Urbana no Hooligans", "Baile Funk de Verão no sábado", "Zoo ganha filhote de tucano", "Férias no Zoo: último dia"): self.assertEqual(r(t), "", t)
    def test_foto_do_lugar_e_convite(self):
        import main
        f = main._foto_do_lugar({"titulo": "Férias no *zoológico*", "onde": "Zoológico Municipal"}, 3)
        self.assertTrue(f and all("/zoo-" in u for u, _ in f)); self.assertEqual(main._foto_do_lugar({"titulo": "Sem água no Centro"}), [])
        cfg = main.load_cfg()
        self.assertEqual(main._perfil_da_colab({"tipo": "EVENTO", "titulo": "Férias no Zoo com museu", "marcar": ["@cascavel_prefa"]}, [], cfg), "")


class GoogleForaDoAr(unittest.TestCase):
    """31/12: o Google respondeu 503 em todas as buscas de uma rodada e sobraram 30 notícias de 195."""
    def test_cai_no_bing(self):
        import news
        from types import SimpleNamespace as N
        pedidos = []
        def get(u, **k):
            pedidos.append(u); return N(status_code=503 if "google" in u else 200, content=b"<rss><channel><item><title>Sem agua no Centro de Cascavel</title></item></channel></rss>")
        G = "https://news.google.com/rss/search?q=site:catve.com+Cascavel+when:2d&hl=pt-BR&gl=BR&ceid=BR:pt-419"
        with mock.patch.object(news.requests, "get", get), mock.patch.object(news.time, "sleep"), mock.patch.dict(news.GOOGLE, {"falhas": 0}):
            for _ in range(3): self.assertEqual(len(news._fetch_feed(G).entries), 1)
        self.assertEqual(sum("google" in u for u in pedidos), 4)  # 2 tentativas em 2 buscas; a 3ª já vai direto
        self.assertIn("bing.com/news/search?q=site%3Acatve.com+Cascavel&", pedidos[-1])
        us = news.bing_de("https://news.google.com/rss/search?q=Cascavel+(Sanepar+OR+Copel+OR+%22sem+%C3%A1gua%22)+when:2d&hl=pt-BR")
        self.assertEqual(len(us), 3); self.assertIn("Cascavel+Paran%C3%A1+Copel&", us[1])


class RespostaEmPublico(unittest.TestCase):
    """31/12: o que o robô responde em público passa por uma última conferência, e o registro não mostra leitor."""
    def test_conferencia(self):
        import writer, main
        L = "Vai soltar fogos? Multa de R$ 1,2 mil. Denúncia: 153. @cascavel_prefa"
        r = lambda t: writer.resposta_segura(t, L)
        self.assertEqual(r("Boa! A denúncia é no 153 mesmo 🎆"), "Boa! A denúncia é no 153 mesmo 🎆")
        for t in ("Liga no 3321-5500", "Entra em www.golpe.com", "Fala com o @fulano.pix", "Sou uma inteligência artificial", "x" * 300, ""): self.assertIsNone(r(t), t)
        for t in ("quem é o dono dessa página?", "é do mesmo dono da outra?", "isso é robô?"): self.assertTrue(main.PERGUNTA_DONO.search(t), t)
        for t in ("o dono do bar é gente boa", "quem vai?"): self.assertFalse(main.PERGUNTA_DONO.search(t), t)
    def test_registro_sem_leitor(self):
        fonte = (Path(__file__).resolve().parent.parent / "src" / "main.py").read_text(encoding="utf-8")
        self.assertNotIn('print(f"@{c.get(', fonte)


class NoiteEspecial(unittest.TestCase):
    def test_so_na_data(self):
        import main, weather
        from datetime import datetime
        from unittest import mock
        with mock.patch.object(weather, "noite", return_value={"prob": 15, "mm": 0, "temp": 21}), \
                mock.patch.object(weather, "alerta_inmet", return_value={"tipo": "Tempestade"}):
            r = main._noite_especial(datetime(2026, 12, 31, 7, 10))
            self.assertEqual((r["resposta"], r["prob"], r["quando"]), ("Chance pequena", 15, "na virada"))
            self.assertIn("Inmet", r["aviso"])
            self.assertIsNone(main._noite_especial(datetime(2027, 1, 1, 7, 10)))
        with mock.patch.object(weather, "noite", return_value={}):
            self.assertIsNone(main._noite_especial(datetime(2026, 12, 31, 7, 10)))


class DiaCheio(unittest.TestCase):
    """31/12: o teto de posts conta o que está marcado, não só o que já saiu."""
    def test_conta_marcados(self):
        import main
        from datetime import datetime
        from unittest import mock
        def cheio(saiu, marcados, dia, auto=True, agenda=None):
            with mock.patch.object(main, "_posts_hoje", return_value=saiu), mock.patch.object(main, "_fila_de_hoje", return_value=marcados), \
                    mock.patch.object(main, "AUTOMATICO", auto), mock.patch.object(main.fiscal, "diario", return_value=agenda or {}):
                return main._dia_cheio(agora=datetime(2026, 12, dia, 8, 25, tzinfo=main.BRT))
        self.assertTrue(cheio(0, 2, 31))       # quinta: 2 marcados + agenda
        self.assertFalse(cheio(0, 2, 30))      # quarta: ainda cabe uma notícia
        self.assertFalse(cheio(0, 2, 31, agenda={"agenda": {"situacao": "feito"}}))
        self.assertFalse(cheio(0, 5, 31, auto=False))  # pedido na mão passa
        self.assertTrue(cheio(3, 0, 30, auto=False))


class Bombou(unittest.TestCase):
    """31/12: o post do Livinho alcançou 7.321 pessoas e quase ninguém foi convidado a seguir."""
    def test_convida_uma_vez(self):
        import main, tempfile
        from datetime import datetime, timezone, timedelta
        from unittest import mock
        t = lambda h: (datetime.now(timezone.utc) - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%S+0000")
        posts = [dict(id="1", timestamp=t(3), like_count=134, comments_count=16, caption="Show cancelado"), dict(id="2", timestamp=t(3), like_count=4, caption="Normal"),
                 dict(id="3", timestamp=t(80), like_count=200, caption="Velho"), dict(id="4", timestamp=t(3), like_count=90, caption="📢 Publicidade")]
        ig = mock.Mock()
        with tempfile.TemporaryDirectory() as d, mock.patch.object(main, "QUENTE_ARQ", Path(d) / "b.json"), mock.patch.object(main, "DRY", False), mock.patch.object(main, "_avisa"):
            main._aproveita_bombou(ig, posts); main._aproveita_bombou(ig, posts)
        self.assertEqual([c.args[0] for c in ig.comenta.call_args_list], ["1"])

    def test_segue_no_segundo_slide(self):
        import art
        base = dict(titulo="Falta água", slide2_texto="Quatro bairros relataram falta de água nesta quinta-feira, sem previsão de volta.")
        self.assertIn("Segue o guizo", art.detail_foto(dict(base, tipo="ALERTA")))
        self.assertNotIn("Segue o guizo", art.detail_foto(dict(base, tipo="EVENTO")))


class Gasolina(unittest.TestCase):
    def test_nome_do_posto(self):
        import combustivel as c
        P = {"STOPETROLEO S.A. - COMERCIO DE DERIVADOS": "Stopetroleo", "POSTO PEGORARO CARLOS GOMES": "Posto Pegoraro Carlos Gomes", "AUTO POSTO SAO JOSE LTDA": "Auto Posto São José", "POSTO SANTA ROSA": "Posto Santa Rosa"}
        for a, b in P.items(): self.assertEqual(c._nome_posto(a), b)
        self.assertEqual(c._bonito("PARQUE SAO PAULO"), "Parque São Paulo")
    def test_pesquisa_velha_nao_sai(self):
        import main
        self.assertEqual(main._anp_velha("20/12 a 26/12", date(2026, 12, 29)), 0)
        self.assertEqual(main._anp_velha("27/12 a 02/01", date(2027, 1, 5)), 0)
        self.assertEqual(main._anp_velha("20/12 a 26/12", date(2027, 1, 5)), 0)
        self.assertGreater(main._anp_velha("06/12 a 12/12", date(2027, 1, 5)), 12)
        self.assertGreater(main._anp_velha(""), 12)


class TodosOsFormatos(unittest.TestCase):
    """31/12: o ranking da gasolina quebrava desde sempre (número em esc) e ninguém via, porque o post normal saía no lugar."""
    def test_todo_formato_monta(self):
        import art
        D = {"titulo": "Teste do *guizo*", "tipo": "CIDADE", "selo": "X", "onde": "Centro", "quando": "hoje", "subtitulo": "s", "slide2_texto": "Um texto.", "dados": [{"rotulo": "Preço", "valor": 10}], "cartoes": [{"titulo": "a", "texto": "b"}]}
        E = [{"nome": "Festa", "data": "2027-01-01", "onde": "Pub", "hora": "22h", "preco": 20}, {"nome": "B"}]
        L = [{"nome": "Posto", "info": "Rua", "valor": 5.89}, {"nome": "Dois", "valor": "R$ 6"}]
        W = {"dia": "Quinta", "max": 37, "min": 23, "descricao": "sol", "chuva": 40, "vento": 48, "dica": "d"}
        F = {"foto": lambda: art.cover_photo(D, "x.jpg", swipe=True), "alerta": lambda: art.cover_alert(D), "texto": lambda: art.cover_text(D), "detalhe": lambda: art.detail(D), "detalhe_foto": lambda: art.detail_foto(D, "x.jpg"),
             "servico": lambda: art.servico(D), "ranking": lambda: art.ranking("t", "s", L, "r", swipe=True), "ranking_story": lambda: art.ranking("t", "s", L, h=1920), "capa": lambda: art.agenda_capa("Agenda", "01 A 03", "JAN", E, gancho="*2 rolês*"),
             "grade": lambda: art.agenda_grade("t", "p", E), "evento": lambda: art.agenda_evento(E[1], 1, 2), "evento_story": lambda: art.agenda_evento(E[0], 1, 2, h=1920), "fim": lambda: art.agenda_fim(), "clima": lambda: art.story_weather(W), "segue": lambda: art.cta()}
        for n, f in F.items():
            with self.subTest(n):
                self.assertIn("<body", f())


class AgendaDaVirada(unittest.TestCase):
    """31/12: prévia da agenda com 2 páginas vazias, cartaz bom descartado e "—" no lugar da hora."""
    def test_ia_que_so_pensou_responde_na_segunda(self):
        import writer
        from types import SimpleNamespace as N
        pedidos = []
        def cria(**kw):
            pedidos.append(kw["max_tokens"])
            return N(usage=None, stop_reason="max_tokens" if len(pedidos) == 1 else "end_turn", content=[] if len(pedidos) == 1 else [N(type="text", text="A pub at night")])
        with mock.patch.object(writer, "_client", return_value=N(messages=N(create=cria))), mock.patch.object(writer, "_model", return_value="m"):
            self.assertEqual(writer.cena_evento({"nome": "Rock"}), "A pub at night")
        self.assertGreaterEqual(pedidos[0], 1500); self.assertGreater(pedidos[1], pedidos[0]); writer.USO.clear()
    def test_diz_por_que_pulou(self):
        import writer
        it = [{"source": "x", "title": "t", "summary": "", "key": "k"}]
        with mock.patch.object(writer, "_ask", return_value={"skip": True, "motivo": "só notícia de ontem"}):
            self.assertIsNone(writer.pick_and_write(it, []))
        self.assertEqual(writer.PULOU[0], "só notícia de ontem")
    def test_faxina_nao_leva_cartaz_em_uso(self):
        import radar, tempfile
        with tempfile.TemporaryDirectory() as t, mock.patch.object(radar, "ROOT", Path(t)):
            for n in ("a.jpg", "b.jpg"): (Path(t) / n).write_bytes(b"x")
            velho, vivo, so, orfao = {"img": "a.jpg"}, {"img": "a.jpg"}, {"img": "b.jpg"}, {"img": "sumiu.jpg"}
            radar._limpa_artes([velho, so, vivo, orfao], [vivo, orfao])
            self.assertTrue((Path(t) / "a.jpg").exists()); self.assertFalse((Path(t) / "b.jpg").exists()); self.assertNotIn("img", orfao)
    def test_lista_sem_traco(self):
        import art
        E = [{"nome": "Festa A", "data": "2027-01-01", "onde": "Pub"}, {"nome": "Festa B", "data": "2027-01-02", "hora": "22h", "onde": "Pub"}]
        g = art.agenda_grade("O que fazer", "1 a 3/01", E); self.assertNotIn("—", g); self.assertIn("22h", g)
        p = art.agenda_evento(E[1], 1, 2); self.assertIn("SÁBADO, 2/1", p)


class AvisoUrgente(unittest.TestCase):
    """30/12: a revisão reprovou a faixa, o aviso saiu com a capa velha e o post da fila veio 14 min depois."""
    def test_capa_nao_repete(self):
        import art
        c = art.cover_aviso({"titulo": "*Sem água* no Presidente perto da virada", "faixa": "SEM ÁGUA", "selo": "SEM ÁGUA", "onde": "Bairro Presidente"}, "x.jpg")
        self.assertEqual(c.upper().count("SEM ÁGUA"), 1); self.assertIn("No Presidente", c); self.assertIn("URGENTE", c)

    def test_fila_espera_o_aviso(self):
        import fiscal, tempfile, json as j
        from datetime import datetime
        with tempfile.TemporaryDirectory() as d:
            r = Path(d); (r / "state").mkdir()
            (r / "state/history.json").write_text(j.dumps([{"tipo": "ALERTA", "quando": "20261230-1033"}]))
            ag = lambda h, m: datetime(2026, 12, 30, h, m, tzinfo=fiscal.BRT)
            self.assertTrue(fiscal.aviso_ha_pouco(r, ag(7, 49))); self.assertFalse(fiscal.aviso_ha_pouco(r, ag(8, 40)))


class AvisoDeAgente(unittest.TestCase):
    """Caçador de avisos: só entra na fila o que tem fonte, hora boa e não é repetido."""
    BOM = {"titulo": "Avenida Brasil *interditada* perto do Lago", "tipo": "ALERTA", "urgente": True, "agente": "cacador",
           "slide2_texto": "A pista está fechada no sentido Centro desde as 13h por causa de um vazamento de gás.", "fonte_principal": "Catve e Transitar",
           "legenda": "Avenida Brasil interditada perto do Lago desde as 13h. O desvio é pela rua de trás, com agentes no local. Sai mais cedo de casa e evita o trecho até o fim da tarde.",
           "busca_foto": "rua interditada cone", "fontes_lidas": ["https://catve.com/a", "https://www.transitarcascavel.com.br/b"], "publicar_em": "2026-12-30T14:25"}

    def test_regras(self):
        import valida_aviso as v, tempfile
        from datetime import datetime
        ag = datetime(2026, 12, 30, 14, 20, tzinfo=v.BRT)
        with tempfile.TemporaryDirectory() as d:
            r = Path(d); (r / "state").mkdir(); (r / "config/fila").mkdir(parents=True)
            self.assertEqual(v.erros(self.BOM, r, ag), [])
            self.assertTrue(v.erros({**self.BOM, "publicar_em": "2026-12-31T02:00"}, r, ag))
            self.assertTrue(v.erros({**self.BOM, "fontes_lidas": ["https://catve.com/a", "https://catve.com/c"]}, r, ag))
            self.assertEqual(v.erros({**self.BOM, "fontes_lidas": ["https://transitar/b"], "fonte_oficial": True}, r, ag), [])
            (r / "state/history.json").write_text(json.dumps([{"titulo": "Avenida Brasil fechada no Lago", "quando": "20261230-1500"}]))
            self.assertTrue(v.erros(self.BOM, r, ag)); self.assertEqual(v.erros({**self.BOM, "novidade": "pista liberada em parte"}, r, ag), [])


class PropagandaDemais(unittest.TestCase):
    """31/12: o dono não quer o perfil com propaganda demais."""

    def _raiz(self, d, hist, met=None):
        r = Path(d); (r / "state").mkdir(exist_ok=True)
        (r / "state/history.json").write_text(json.dumps(hist)); (r / "state/metricas.json").write_text(json.dumps({"posts": met or {}}))
        return r

    def test_espera_a_vez(self):
        import fiscal, tempfile
        from datetime import datetime
        ag = datetime(2027, 1, 8, 18, 10, tzinfo=fiscal.BRT)
        item = {"tipo": "DICA", "publicar_em": "2027-01-08T18:00"}
        c = lambda t, q: {"tipo": t, "titulo": "x", "quando": q}
        with tempfile.TemporaryDirectory() as d:
            limpo = [c("CIDADE", f"2027010{i}-1500") for i in range(4, 8)]
            self.assertFalse(fiscal.segura_propaganda(item, self._raiz(d, limpo), ag))
            self.assertTrue(fiscal.segura_propaganda(item, self._raiz(d, limpo + [c("DICA", "20270108-1500")]), ag))  # um logo antes
            dois = [c("DICA", "20270103-1500"), c("DICA", "20270103-2000")] + limpo
            self.assertTrue(fiscal.segura_propaganda(item, self._raiz(d, dois), ag))  # já foram 2 na semana
            r = self._raiz(d, limpo, {"1": {"tipo": "?", "titulo": "📢 Publicidade Duas", "quando": "2027-01-08 12:00"}})
            self.assertTrue(fiscal.segura_propaganda(item, r, ag))  # anúncio feito à mão também conta
            self.assertFalse(fiscal.segura_propaganda({**item, "tipo": "CIDADE"}, r, ag))  # conteúdo nunca espera
            self.assertFalse(fiscal.segura_propaganda({**item, "comercial": "fixo"}, r, ag))
            self.assertTrue(fiscal.segura_propaganda(item, self._raiz(d, limpo), ag.replace(hour=22)))  # atrasado: só perto da hora marcada
            self.assertTrue(fiscal.segura_propaganda(item, self._raiz(d, limpo + [c("CIDADE", "20270108-2040")]), ag))  # saiu conteúdo há 30 min
            (Path(d) / "config/fila").mkdir(parents=True); r = self._raiz(d, limpo)
            (r / "config/fila/escola.json").write_text(json.dumps({"titulo": "Escola", "tipo": "CIDADE", "publicar_em": "2027-01-08T19:00"}))
            self.assertTrue(fiscal.segura_propaganda(item, r, ag))  # e tem conteúdo marcado para daqui a pouco

    def test_hoje_nao_sai_amanha(self):
        """31/12: se o GitHub atrasasse, "Sem plano pra hoje?" sairia no dia 1º."""
        import fiscal
        q = datetime(2026, 12, 31, 14, 3, tzinfo=fiscal.BRT); d = {"titulo": "Sem plano pra hoje?", "legenda": "x", "tipo": "EVENTO", "publicar_em": "2026-12-31T14:00"}
        self.assertFalse(fiscal.segura_propaganda(d, agora=q)); self.assertTrue(fiscal.segura_propaganda(d, agora=q + timedelta(days=1)))
        self.assertTrue(fiscal.venceu({"so_story": True, "publicar_em": "2027-01-03T09:00"}, q + timedelta(days=4)))
        self.assertFalse(fiscal.venceu({"titulo": "Volta às aulas", "legenda": "x", "publicar_em": "2026-12-20T09:00"}, q))
        self.assertFalse(fiscal.venceu({**d, "valido_ate": "2027-01-02"}, q + timedelta(days=1)))

    def test_simulacao_da_fila_real(self):
        """A fila de verdade, simulada: nada fica preso e nenhum post do feed cola no outro."""
        import simula_mes
        saiu, _ = simula_mes.simula(dias=12)
        self.assertEqual([x[1] for x in saiu if x[5]], [])


class CacadorDaNuvem(unittest.TestCase):
    """31/12: em 30/12 o Caçador das 19h20 não rodou porque o PC estava desligado."""

    def test_hora(self):
        import main
        from datetime import datetime
        h = lambda *a: datetime(*a, tzinfo=main.BRT)
        self.assertTrue(main._hora_da_caca(h(2026, 12, 31, 19, 30), {}))
        self.assertFalse(main._hora_da_caca(h(2026, 12, 31, 9, 30), {}))  # quinta de manhã: o PC cobre
        self.assertTrue(main._hora_da_caca(h(2027, 1, 2, 9, 30), {}))  # sábado de manhã
        self.assertFalse(main._hora_da_caca(h(2026, 12, 31, 20, 30), {"cacadas": ["2026-12-31-noite"]}))

    def test_so_entra_confirmado(self):
        import main, news, writer
        from datetime import datetime
        ag = datetime(2026, 12, 31, 19, 30, tzinfo=main.BRT)
        txt = "Moradores de Cascavel ficam sem água no bairro Floresta. " * 10
        pags = {"https://catve.com/a": txt, "https://cgn.inf.br/b": txt, "https://www.sanepar.com.br/c": txt, "https://x.com.br/ce": txt + " Cascavel (CE)"}
        velho = news.article_text, writer.cacar_avisos
        try:
            news.article_text = lambda u: pags.get(u, "")
            for links, vale in ((["https://catve.com/a", "https://cgn.inf.br/b"], 1), (["https://catve.com/a", "https://catve.com/a2"], 0),
                                (["https://www.sanepar.com.br/c"], 1), (["https://catve.com/a", "https://naoabre.com/z"], 0), (["https://catve.com/a", "https://x.com.br/ce"], 0)):
                writer.cacar_avisos = lambda ja, l=links: [{"titulo": "Floresta fica sem água nesta noite", "resumo": "r", "links": l}]
                self.assertEqual(len(main._caca_na_web(ag, {}, [])), vale, links)
        finally:
            news.article_text, writer.cacar_avisos = velho


class ValidadeDoToken(unittest.TestCase):
    def test_avisa_antes(self):
        import main, instagram, tempfile
        from datetime import datetime, date
        vence = int(datetime(2027, 2, 27, 12, tzinfo=main.BRT).timestamp())
        class Falso:
            token = "SEGREDO"
            def _get(self, path, **k): return {"data": {"expires_at": vence, "data_access_expires_at": 0}}
        antes = instagram.IG, main._avisa, main.ROOT; avisos = []
        try:
            with tempfile.TemporaryDirectory() as d:
                (Path(d) / "state").mkdir(); main.ROOT = Path(d)
                instagram.IG, main._avisa = Falso, avisos.append
                self.assertEqual(main._validade_token(date(2027, 2, 10)), 17); self.assertEqual(avisos, [])
                self.assertEqual(main._validade_token(date(2027, 2, 22)), 5); self.assertEqual(len(avisos), 1)
                self.assertNotIn("SEGREDO", avisos[0] + (Path(d) / "state/token.json").read_text())
        finally:
            instagram.IG, main._avisa, main.ROOT = antes


class CartoesDoSlide2(unittest.TestCase):
    """31/12: a página de dentro do post automático vira cartões, como nos feitos à mão."""

    def test_texto_vira_cartao(self):
        import art
        c = art._cartoes({"slide2_texto": "Faltou água no sábado. A Sanepar culpa o calor. O consumo subiu. Sem água? Liga pra Sanepar. O número é 0800 200 0115. Salva aí."})
        self.assertLessEqual(len(c), 4)
        self.assertTrue(any("Sem água? Liga" in x for _, x in c))  # pergunta não se separa da resposta
        self.assertEqual("".join(x for _, x in c).count("0115"), 1)

    def test_cartao_da_ia(self):
        import art
        bons = [{"titulo": "Onde foi", "texto": "No Centro."}, {"titulo": "Até quando", "texto": "Até sexta."}]
        self.assertEqual(art._cartoes({"cartoes": bons, "slide2_texto": "Outro."})[0], ("Onde foi", "No Centro."))
        self.assertEqual(art._cartoes({"cartoes": bons[:1], "slide2_texto": "Outro."}), [("", "Outro.")])  # um só não dá página


class ImagemFaltando(unittest.TestCase):
    def test_acha(self):
        import main, tempfile
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "media/fotos").mkdir(parents=True); (Path(d) / "media/fotos/a.jpg").write_text("x")
            U = "https://raw.githubusercontent.com/x/y/main/media/fotos/"
            self.assertEqual(main._imagens_faltando({"slides": [U + "a.jpg", U + "b.jpg", "https://outro.com/c.jpg"]}, Path(d)), ["media/fotos/b.jpg"])
            self.assertEqual(main._imagens_faltando({"arte": "media/fotos/a.jpg"}, Path(d)), [])

    def test_fila_real_completa(self):
        import main, fiscal
        for _, f in fiscal.fila(main.ROOT):
            self.assertEqual(main._imagens_faltando(json.loads(f.read_text(encoding="utf-8"))), [], f.name)


class JaEstaNaFila(unittest.TestCase):
    def test_nao_queima_o_post_da_fila(self):
        import main
        antes = main._titulos_da_fila
        try:
            main._titulos_da_fila = lambda *a, **k: ["Concurso da Prefeitura de Cascavel paga até R$ 27,6 mil", "IPVA 2027: o dia de pagar pelo final da placa"]
            self.assertTrue(main._ja_agendado("Concurso com salário de até *R$ 27,6 mil*"))
            self.assertTrue(main._ja_agendado("IPVA 2027: veja o final da placa"))
            self.assertFalse(main._ja_agendado("Obra na Avenida Brasil para o trânsito"))
        finally:
            main._titulos_da_fila = antes


if __name__ == "__main__":
    unittest.main(verbosity=1)
