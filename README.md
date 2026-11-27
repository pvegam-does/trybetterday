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

## Descubrimiento en buscadores

`public/` es la fuente de las páginas existentes; las copias HTML de la raíz son
antiguas y no se despliegan. Publicar siempre la salida de `--mode release` en
`dist/`, con la configuración de `vercel.json`.

Para publicar de forma duradera, confirmar los cambios en Git y enviarlos a
`main`, que activa la publicación de Vercel. Un despliegue manual desde archivos
locales sin confirmar puede ser sustituido por una publicación posterior desde
Git que no los contenga. Antes de publicar, ejecutar las comprobaciones anteriores
y verificar que la salida conserva los artículos aprobados y el favicon.

La construcción añade canonical y Open Graph a las páginas, describe la web y
la app mediante WebSite/MobileApplication JSON-LD en la portada y enlaza los
artículos con la identidad del sitio. `/help` se redirige permanentemente a
`/support`; su HTML generado también usa el contenido y canonical de soporte.
`robots.txt` permite el rastreo, incluido OAI-SearchBot, y anuncia el sitemap.
La maqueta conserva `noindex` y no emite canonical ni JSON-LD de producción.
`check-editorial.py` comprueba estas condiciones; no demuestra indexación real.

Después de publicar:

1. Verificar la propiedad de dominio `trybetterday.com` en
   [Google Search Console](https://search.google.com/search-console/). Revisar
   Indexación de páginas e inspeccionar `https://www.trybetterday.com/`: resultado
   de indexación, último rastreo, canonical declarada y elegida por Google.
   Comparar el informe de indexación con la prueba de URL publicada.
2. Enviar `https://www.trybetterday.com/sitemap.xml`. Solicitar indexación de la
   portada y de los artículos publicados después de resolver los motivos que
   indique Search Console. Repetir solicitudes no acelera el rastreo.
3. En App Store Connect, revisar cada localización: Marketing URL =
   `https://www.trybetterday.com/`; Support URL =
   `https://www.trybetterday.com/support`; Privacy Policy URL =
   `https://www.trybetterday.com/privacy`. Aplicar los cambios cuando lo permita
   el estado de la versión y comprobar después la ficha pública.
4. Revisar enlaces en perfiles y menciones existentes para que identifiquen la
   web oficial, además de la descarga. Medir impresiones y clics de consultas de
   marca y enlaces de referencia; añadir contenido que responda dudas reales.

El marcado de la app describe hechos públicos; no inventa precios ni reseñas
para obtener resultados enriquecidos. No se promete indexación, posición o cita
de asistentes. Las bases SEO también se aplican a la búsqueda con IA de Google;
no exige un archivo `llms.txt`. Permitir OAI-SearchBot habilita acceso para
búsqueda, pero no garantiza aparecer en las respuestas de ChatGPT.

Referencias: [Google: nombre del sitio](https://developers.google.com/search/docs/appearance/site-names),
[Google: IA y tu web](https://developers.google.com/search/docs/appearance/ai-features),
[Google: solicitar rastreo](https://developers.google.com/search/docs/crawling-indexing/ask-google-to-recrawl),
[OpenAI: rastreadores](https://developers.openai.com/api/docs/bots),
[Apple: Marketing URL y Support URL](https://developer.apple.com/help/app-store-connect/reference/app-information/platform-version-information).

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
