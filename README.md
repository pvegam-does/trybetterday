# Betterday website

Sitio estático de Betterday con sección editorial publicada.
Requiere Python 3.9 o posterior; no necesita instalar paquetes.

## Ejecutar la maqueta

```sh
python3 scripts/build-editorial.py
python3 serve-local.py --directory .preview --port 4174 --noindex
```

Abrir `http://127.0.0.1:4174/`, `/articles` y
`/articles/reflect-on-your-day-without-writing`.
La maqueta reproduce localmente el artículo publicado; sus avisos son solo de previsualización.
Tras regenerar, recargar el navegador. Detener el servidor con Ctrl-C.

## Comprobar y preparar una salida

```sh
python3 scripts/check-editorial.py
python3 scripts/check-handoffs.py
python3 scripts/check-integration.py
python3 scripts/build-editorial.py --mode release
```

El comando `--mode release` genera `dist/` con contenido aprobado; no despliega.
Los borradores quedan excluidos. `vercel.json` configura esa construcción y sirve
`dist/`. Primera publicación: 20 de noviembre de 2026.

Artículo: https://www.trybetterday.com/articles/reflect-on-your-day-without-writing
Evidencia y recibo: `docs/articles/handoffs/production/` y `docs/articles/handoffs/outgoing/`.

## Documentación de trabajo

La investigación, los criterios, las decisiones y el procedimiento de publicación
están organizados en `docs/README.md`, con el área editorial en `docs/articles/`.
Por ahora `docs/` está ignorada en Git mientras se decide dónde compartirla; no
estará disponible en un clon nuevo ni respaldada mediante Git. El README raíz se
limita a estas instrucciones de entrada.

Los paquetes de Content se reciben en `docs/articles/handoffs/incoming/`, separados
del contenido que construye la web. El procedimiento está en
`docs/articles/handoffs/README.md`; recibir una entrega no la publica.

La documentación se mantiene fuera de `public/` y de las salidas generadas.
`.vercelignore` añade exclusiones para despliegues mediante CLI. Los controles
`noindex` de la maqueta no sustituyen una protección de acceso.
