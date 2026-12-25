// Mock mínimo da API do Figma pra rodar code.js fora do editor
let id=0;
class Node{constructor(type){this.type=type;this.id=++id;this.children=[];this.name='';this.width=100;this.height=40;this.layoutMode='NONE';this.fills=[];this.strokes=[];this.effects=[];}
 appendChild(c){if(c.parent)c.parent.children=c.parent.children.filter(x=>x!==c);c.parent=this;this.children.push(c);return c;}
 resize(w,h){this.width=w;this.height=h;}
 remove(){if(this.parent)this.parent.children=this.parent.children.filter(x=>x!==this);}}
global.figma={root:{children:[{name:'Componentes',children:[],appendChild(c){c.parent=this;this.children.push(c);}}]},
 currentPage:null,
 async setCurrentPageAsync(p){this.currentPage=p;},
 createPage(){const p=new Node('PAGE');this.root.children.push(p);return p;},
 async loadFontAsync(){},
 createText(){return new Node('TEXT');},
 createFrame(){return new Node('FRAME');},
 createComponent(){return new Node('COMPONENT');},
 combineAsVariants(comps,page){const s=new Node('COMPONENT_SET');comps.forEach(c=>s.appendChild(c));page.appendChild(s);return s;},
 viewport:{scrollAndZoomIntoView(){}},
 closePlugin(msg){console.log('CLOSE:',msg);}};
figma.currentPage=figma.root.children[0];
require(require('path').join(__dirname,'code.js'));
setTimeout(()=>{const page=figma.root.children[0];const root=page.children[0];
 console.log('root children:',root?root.children.length:0);
 root&&root.children.forEach(w=>console.log('-',w.name, w.children.map(c=>c.type+':'+(c.children?c.children.length:0)).join(',')));},500);
