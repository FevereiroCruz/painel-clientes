#!/usr/bin/env python3
"""Regera um painel manual (montado fora da rotina de planilhas) a partir do estado criptografado.

Uso:
  python3 tools/build_manual.py --config CONFIG.json --cliente ekko-parts [--varredura-resumo]

- O cliente vem de cfg['paineisManuais'] (id, slug, codigo, stateKey).
- O estado (state/<id>.enc) guarda tudo o que o painel mostra (procs, occ, cols, plano, notifs, metodo,
  provas...) e também dados internos da rotina (termos, oficiais, anuncios, historico, nextSeq...).
  As chaves de INTERNAS ficam só no estado; todo o resto (inclusive abas extras, como valuation) vai para o painel.
- O modelo visual é o próprio <slug>/index.html já publicado: só o bloco de dados é trocado.
- Atualiza também, no painel do escritório, a linha deste cliente (data, ocorrências, riscos).
- Imprime o resumo da linha atualizada; a rotina deve copiar os mesmos valores para o config.json.
"""
import argparse, base64, datetime, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_panel as bp
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

ROOT = bp.ROOT
# dados internos da rotina: ficam só no estado, nunca vão para o painel do cliente
INTERNAS = {'termos', 'oficiais', 'anuncios', 'anunciantesGoogle', 'historico', 'nextSeq', 'nextCol',
            'vigilancia', 'ultimaBingYahoo', 'mlBase', 'famMap', 'cnpjMap', 'notifsAjustes'}
PAYLOAD_RE = re.compile(r'(<script type="application/json" id="payload">).*?(</script>)', re.S)


def decrypt_payload(html, code):
    p = json.loads(PAYLOAD_RE.search(html).group(0).split('>', 1)[1].rsplit('<', 1)[0])
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=base64.b64decode(p['salt']),
                     iterations=p['it']).derive(code.encode())
    return json.loads(AESGCM(key).decrypt(base64.b64decode(p['iv']), base64.b64decode(p['ct']), None))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--config', required=True)
    ap.add_argument('--cliente', required=True)
    a = ap.parse_args()
    cfg = json.load(open(a.config))
    c = next(x for x in cfg.get('paineisManuais', []) if x['id'] == a.cliente)
    now = datetime.datetime.now(bp.TZ)
    st = bp.load_state(os.path.join(ROOT, 'state', c['id'] + '.enc'), c['stateKey'])
    st['atualizado'] = now.strftime('%d/%m/%Y, %Hh%M')
    bp.save_state(os.path.join(ROOT, 'state', c['id'] + '.enc'), c['stateKey'], st)
    data = {k: v for k, v in st.items() if k not in INTERNAS}
    page = os.path.join(ROOT, c['slug'], 'index.html')
    html = open(page).read()
    payload = bp.encrypt_payload(data, c['codigo'])
    html, n = PAYLOAD_RE.subn(lambda m: m.group(1) + payload + m.group(2), html, count=1)
    assert n == 1, 'bloco de dados não encontrado no painel'
    open(page, 'w').write(html)
    # painel do escritório: atualiza só a linha deste cliente
    occ = st.get('occ', [])
    aberto = lambda o: o.get('status') not in ('Removido', 'Arquivado')
    linha = dict(ultima=now.strftime('%d/%m/%Y'), varredura=str(st.get('varredura', '')).split(',')[0],
                 ocorrencias=len(occ), criticas=sum(1 for o in occ if o.get('risco') == 'Crítico' and aberto(o)),
                 altas=sum(1 for o in occ if o.get('risco') == 'Alto' and aberto(o)),
                 processos=len(st.get('procs', [])),
                 notifAbertas=sum(1 for n in st.get('notifs', []) if not n.get('concluida')))
    opage = os.path.join(ROOT, cfg['officeSlug'], 'index.html')
    ohtml = open(opage).read()
    od = decrypt_payload(ohtml, cfg['master'])
    for x in od['paineis']:
        if x.get('id') == c['id']:
            x.update(linha)
    od['atualizado'] = now.strftime('%d/%m/%Y, %Hh%M')
    opay = bp.encrypt_payload(od, cfg['master'])
    tpl = open(os.path.join(bp.TOOLS, 'office_template.html')).read()
    av = open(os.path.join(bp.TOOLS, 'avatar.b64')).read().strip()
    open(opage, 'w').write(tpl.replace('__AV__', av).replace('__P__', opay))
    print(json.dumps(dict(cliente=c['id'], **linha), ensure_ascii=False))


if __name__ == '__main__':
    main()
