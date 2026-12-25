import React, {useEffect, useRef, useState} from 'react'
import * as d3 from 'd3'

export default function GraphMap({graph}) {
  const ref = useRef(null)
  const [selected,setSelected] = useState(null)
  useEffect(() => {
    if (!graph || !graph.nodes || !graph.nodes.length || !ref.current) return
    const nodes = graph.nodes.slice(0,350).map(node => ({...node}))
    const ids = new Set(nodes.map(n => n.id))
    const edges = (graph.edges || []).filter(e => ids.has(e.source) && ids.has(e.target)).map(e => ({...e}))
    const width = 900, height = 520
    const svg = d3.select(ref.current)
    svg.selectAll('*').remove()
    svg.attr('viewBox', '0 0 ' + width + ' ' + height)
    const layer=svg.append('g')
    svg.call(d3.zoom().scaleExtent([.2, 7]).on('zoom',event=>layer.attr('transform',event.transform)))
    const colors=d3.scaleOrdinal(d3.schemeTableau10)
    const links=layer.append('g').attr('stroke','#999').attr('stroke-opacity',.35)
      .selectAll('line').data(edges).join('line')
    const circles=layer.append('g').selectAll('circle').data(nodes).join('circle')
      .attr('r',d=>5+Math.sqrt(Math.max(0,d.link_flow||0))*24)
      .attr('fill',d=>colors(d.section)).attr('stroke','#fff')
      .attr('stroke-width',1).attr('cursor','pointer')
      .on('click',(e,d)=>setSelected(d))
    circles.append('title').text(d=>d.id)
    const sim=d3.forceSimulation(nodes)
      .force('link',d3.forceLink(edges).id(d=>d.id).distance(90))
      .force('charge',d3.forceManyBody().strength(-125))
      .force('center',d3.forceCenter(width/2,height/2))
      .force('collision',d3.forceCollide(14))
      .on('tick',()=>{
        links.attr('x1',d=>d.source.x).attr('y1',d=>d.source.y)
          .attr('x2',d=>d.target.x).attr('y2',d=>d.target.y)
        circles.attr('cx',d=>d.x).attr('cy',d=>d.y)
      })
    circles.call(d3.drag()
      .on('start',(e,d)=>{if(!e.active)sim.alphaTarget(.2).restart();d.fx=d.x;d.fy=d.y})
      .on('drag',(e,d)=>{d.fx=e.x;d.fy=e.y})
      .on('end',(e,d)=>{if(!e.active)sim.alphaTarget(0);d.fx=null;d.fy=null}))
    return ()=>sim.stop()
  },[graph])
  if(!graph || !graph.nodes || !graph.nodes.length) return <p className="muted">No internal link graph in this crawl.</p>
  return <div><p className="muted">Drag, zoom and select nodes. This is a sample graph, not Google's PageRank.</p>
    <svg ref={ref} className="graph-svg" aria-label="Graph of crawled internal links"/>
    {selected && <p className="selected-node"><strong>{selected.id}</strong><span>Inbound {selected.incoming} · Outbound {selected.outgoing} · Flow {selected.link_flow}</span></p>}
  </div>
}
