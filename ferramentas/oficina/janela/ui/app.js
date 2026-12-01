(function () {
  const CAMADAS = [
    ["registro", "alinhar"],
    ["reconstrucao", "reconstruir 2x"],
    ["media", "cor"],
    ["polimento", "polir"],
  ];
  const LEITURA = [
    ["leitura", "ler com o Claude"],
  ];
  const imagens = {};

  function el(tag, classe, texto) {
    const e = document.createElement(tag);
    if (classe) e.className = classe;
    if (texto !== undefined) e.textContent = texto;
    return e;
  }

  function nome(o) {
    const foto = o.foto.slice(0, 4) + (o.foto.replace(/\.[^.]+$/, "").endsWith("_ia") ? " melhorada" : "");
    return o.placa + " / " + foto + (o.tipo === "analise" ? " · leitura com IA" : " · aumento");
  }

  function mostraBox(ok) {
    const b = document.getElementById("box");
    b.textContent = ok ? "box: ligada" : "box: desligada";
    b.className = "selo " + (ok ? "ok" : "fora");
  }

  function mostraFila(fila) {
    const ul = document.getElementById("fila");
    ul.replaceChildren(...fila.map((o) => el("li", "", nome(o))));
    document.getElementById("fila-vazia").hidden = fila.length > 0;
  }

  function mostraAtual(atual) {
    const div = document.getElementById("atual");
    document.getElementById("atual-vazio").hidden = !!atual;
    if (!atual) return div.replaceChildren();
    const camadas = el("div", "camadas");
    const lista = atual.tipo === "analise" ? LEITURA : CAMADAS;
    const agora = lista.findIndex(([id]) => id === atual.camada);
    lista.forEach(([, rotulo], i) => {
      camadas.append(el("span", "camada" + (i < agora ? " feita" : i === agora ? " agora" : ""), rotulo));
    });
    div.replaceChildren(el("div", "", nome(atual)), camadas);
  }

  function figura(id, qual, legenda) {
    const f = el("figure");
    const img = el("img");
    img.alt = legenda;
    const chave = id + ":" + qual;
    if (imagens[chave]) {
      img.src = imagens[chave];
    } else {
      window.pywebview.api.imagem(id, qual).then((url) => {
        imagens[chave] = url;
        img.src = url;
      });
    }
    f.append(img, el("figcaption", "", legenda));
    return f;
  }

  function mostraProntas(prontas) {
    const div = document.getElementById("prontas");
    document.getElementById("prontas-vazio").hidden = prontas.length > 0;
    div.replaceChildren(...prontas.map((p) => {
      const item = el("div", "pronta" + (p.estado === "erro" ? " erro" : ""));
      const titulo = el("div", "titulo");
      titulo.append(el("span", "", nome(p)), el("span", "", p.estado === "erro" ? "erro" : p.segundos + " s"));
      item.append(titulo);
      if (p.estado === "erro") {
        item.append(el("div", "info", (p.tipo === "analise" ? "leitura: " : "") + (p.motivo || "")));
      } else if (p.tipo === "analise") {
        item.append(el("div", "leitura", "Leitura com IA: " + p.leitura));
        const par = el("div", "par");
        const lida = p.imagem_lida || "";
        par.append(figura(p.id, "antes", "imagem lida: " + lida.slice(0, 4) + (lida.endsWith("_ia.png") ? " melhorada" : "")));
        item.append(par);
      } else {
        item.append(el("div", "info", p.usados + " de " + p.n + " quadros · cobertura " + Math.round(p.cobertura * 100) + "%"));
        const par = el("div", "par");
        par.append(figura(p.id, "antes", "antes (1 quadro)"), figura(p.id, "depois", "depois (2x)"));
        item.append(par);
      }
      return item;
    }));
  }

  let ultimo = "";
  async function atualiza() {
    const e = await window.pywebview.api.estado();
    const chave = JSON.stringify(e);
    if (chave === ultimo) return;
    ultimo = chave;
    mostraBox(e.box);
    mostraFila(e.fila);
    mostraAtual(e.atual);
    mostraProntas(e.prontas);
  }

  window.addEventListener("pywebviewready", () => {
    atualiza();
    setInterval(atualiza, 1000);
  });
})();
