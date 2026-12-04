// Record source evidence without loading the reviewed application.
module.exports = function frameworkFacts(ts,file,facts) {
  const info=facts.framework={verbs:[],requests:[],handlers:[],mounts:[],routers:[],assets:[],serverRoutes:[],settings:{},matchers:null,links:[],directives:[]};
  const line=n=>file.getLineAndCharacterOfPosition(n.getStart(file)).line+1;
  const text=n=>n && ts.isStringLiteralLike(n)?n.text:null;
  const name=n=>n && ts.isIdentifier(n)?n.text:null;
  const prop=(obj,key)=>obj && ts.isObjectLiteralExpression(obj)?obj.properties.find(p=>p.name && (p.name.text===key)):null;
  const verbs=new Set(['GET','POST','PUT','PATCH','DELETE','HEAD','OPTIONS']);
  function matcher(node) {
    if(!node)return [];
    if(ts.isArrayLiteralExpression(node))return node.elements.flatMap(matcher);
    const s=text(node);
    if(s!==null)return [s];
    if(ts.isObjectLiteralExpression(node))return matcher(prop(node,'source')?.initializer);
    return ['<computed>'];
  }
  const libs=new Map(),routers=new Set(), clients=new Set(),linkTags=new Set();
  function classify(local,source) {
    if(['express','fastify','node:http','http','node:https','https'].includes(source))libs.set(local,source);
    if(source==='axios')clients.add(local);
    if(source==='next/link')linkTags.add(local);
  }
  function sourceOfRequire(n){
    return n && ts.isCallExpression(n)&&name(n.expression)==='require'?text(n.arguments[0]):null;
  }
  for(const stmt of file.statements){
    if(!ts.isExpressionStatement(stmt)||text(stmt.expression)===null)break;
    if(['use client','use server'].includes(text(stmt.expression)))info.directives.push(text(stmt.expression));
  }
  for(const stmt of file.statements){
    if(ts.isImportEqualsDeclaration(stmt)&&ts.isExternalModuleReference(stmt.moduleReference)){
      const spec=text(stmt.moduleReference.expression);
      if(spec)facts.modules.push([spec,line(stmt),'requires',[[stmt.name.text,'*']]]);
    }
    if(ts.isImportDeclaration(stmt)){
      const clause=stmt.importClause;
      if(clause?.name)classify(clause.name.text,text(stmt.moduleSpecifier));
      if(clause?.namedBindings && ts.isNamespaceImport(clause.namedBindings))classify(clause.namedBindings.name.text,text(stmt.moduleSpecifier));
      if(clause?.namedBindings && ts.isNamedImports(clause.namedBindings))
        for(const el of clause.namedBindings.elements)classify(el.name.text,text(stmt.moduleSpecifier));
    }
    
    if(ts.isVariableStatement(stmt))for(const d of stmt.declarationList.declarations){
      const local=name(d.name),source=sourceOfRequire(d.initializer);
      if(local&&source)classify(local,source);
      if(source && ts.isObjectBindingPattern(d.name))for(const el of d.name.elements)classify(el.name.text,source);
    }
  }
  for(const stmt of file.statements){
    if(stmt.modifiers?.some(m=>m.kind===ts.SyntaxKind.ExportKeyword)){
      if(stmt.name&&verbs.has(stmt.name.text))info.verbs.push(stmt.name.text);
      if(ts.isVariableStatement(stmt))for(const d of stmt.declarationList.declarations){
        if(verbs.has(d.name.text))info.verbs.push(d.name.text);
        if(d.name.text==='config'){const m=prop(d.initializer,'matcher');if(m)info.matchers=matcher(m.initializer);}
      }
      if(ts.isExportDeclaration(stmt)&&stmt.exportClause?.elements)for(const el of stmt.exportClause.elements)if(verbs.has(el.name.text))info.verbs.push(el.name.text);
    }
    if(!ts.isVariableStatement(stmt))continue;
    for(const d of stmt.declarationList.declarations){
      const init=d.initializer;
      if(!init||!ts.isCallExpression(init))continue;
      const local=name(d.name),expr=init.expression;
      const root=ts.isPropertyAccessExpression(expr)?name(expr.expression):name(expr);
      if(local&&(['express','fastify'].includes(libs.get(root))||['express','fastify'].includes(sourceOfRequire(expr))))routers.add(local);
      const source=sourceOfRequire(init);
      if(source){
        const bindings=local?[[local,'*']]:ts.isObjectBindingPattern(d.name)?d.name.elements.map(el=>[el.name.text,el.propertyName?.text||el.name.text]):[];
        facts.modules.push([source,line(init),'requires',bindings]);
      }
    }
  }
  function exported(key,expr,n){
    if(!key||!expr)return;
    let value=expr;
    if(ts.isIdentifier(expr))value=file.statements.find(s=>ts.isFunctionDeclaration(s)&&s.name?.text===expr.text)||expr;
    const signature=value.parameters?JSON.stringify(value.parameters.map(p=>p.getText(file))):'value';
    Object.defineProperty(facts.definitions,key,{value:[signature,line(n),file.getLineAndCharacterOfPosition(n.end).line+1],configurable:true,enumerable:true});
  }
  function httpServer(n){
    const expr=n.expression;
    const receiver=ts.isPropertyAccessExpression(expr)?name(expr.expression):name(expr);
    if(!['http','https','node:http','node:https'].includes(libs.get(receiver)))return;
    if(ts.isPropertyAccessExpression(expr)&&expr.name.text!=='createServer')return;
    const callback=n.arguments[n.arguments.length-1];
    if(!callback || !callback.parameters?.length || !callback.body)return;
    const req=name(callback.parameters[0].name);
    if(!req)return;
    function conditions(cond,out){
      if(!ts.isBinaryExpression(cond))return;
      if(cond.operatorToken.kind===ts.SyntaxKind.AmpersandAmpersandToken){
        conditions(cond.left,out);conditions(cond.right,out);return;
      }
      if(![ts.SyntaxKind.EqualsEqualsEqualsToken,ts.SyntaxKind.EqualsEqualsToken].includes(cond.operatorToken.kind))return;
      for(const [a,b] of [[cond.left,cond.right],[cond.right,cond.left]]){
        if(ts.isPropertyAccessExpression(a)&&name(a.expression)===req&&text(b)!==null)out[a.name.text]=text(b);
      }
    }
    function scan(child){
      if(ts.isIfStatement(child)){
        const match={};conditions(child.expression,match);
        if(match.url?.startsWith('/'))info.serverRoutes.push([match.method||'ANY',match.url,line(child)]);
      }
      ts.forEachChild(child,scan);
    }
    scan(callback.body);
  }
  function prefixAt(n) {
    const segments=[];
    for(let p=n.parent;p;p=p.parent){
      if(!ts.isCallExpression(p)||!ts.isPropertyAccessExpression(p.expression)||p.expression.name.text!=='register')continue;
      const prefix=text(prop(p.arguments[1],'prefix')?.initializer);
      if(prefix)segments.unshift(prefix.replace(/\/$/,''));
    }
    return segments.join('');
  }
  function visit(n){
    if(ts.isPropertyAssignment(n)&&['pageExtensions','basePath'].includes(n.name.text)){
      if(n.name.text==='basePath'&&text(n.initializer)!==null)info.settings.basePath=text(n.initializer);
      if(n.name.text==='pageExtensions'&&ts.isArrayLiteralExpression(n.initializer)&&n.initializer.elements.every(e=>text(e)!==null))
        info.settings.pageExtensions=n.initializer.elements.map(text);
    }
    if((ts.isFunctionDeclaration(n)||ts.isFunctionExpression(n)||ts.isArrowFunction(n)) && n.parameters.length && n.body){
      const parent=n.parent;
      const registered=ts.isCallExpression(parent)&&ts.isPropertyAccessExpression(parent.expression)&&parent.expression.name.text==='register'&&routers.has(name(parent.expression.expression));
      const exported=n.modifiers?.some(m=>m.kind===ts.SyntaxKind.ExportKeyword)||ts.isBinaryExpression(parent)&&parent.left.getText(file)==='module.exports';
      const receiver=name(n.parameters[0].name);
      if(receiver && (registered || exported&&['fastify','fastifyInstance'].includes(receiver)))routers.add(receiver);
    }
    if(ts.isNewExpression(n)&&name(n.expression)==='URL'&&text(n.arguments?.[0])?.startsWith('.')&&n.arguments[1]?.getText(file)==='import.meta.url'){
      info.assets.push([text(n.arguments[0]),line(n)]);
    }
    if(ts.isBinaryExpression(n)&&n.operatorToken.kind===ts.SyntaxKind.EqualsToken){
      const target=n.left.getText(file);
      if(target==='module.exports'){
        if(ts.isObjectLiteralExpression(n.right))for(const p of n.right.properties)exported(p.name?.text,p.initializer||p,n);
        else exported('default',n.right,n);
      }else if(/^(module\.exports|exports)\.\w+$/.test(target))exported(target.split('.').pop(),n.right,n);
    }
    if(ts.isCallExpression(n)){
      if(ts.isPropertyAccessExpression(n.expression)&&name(n.expression.expression)==='require'&&n.expression.name.text==='resolve'&&text(n.arguments[0]))
        facts.modules.push([text(n.arguments[0]),line(n),'requires',[]]);
      httpServer(n);
      const expr=n.expression,location=text(n.arguments[0]);
      if(name(expr)==='fetch'&&!location)facts.unresolved.push([line(n),'Computed HTTP request target']);
      if(name(expr)==='fetch'&&location){
        const options=n.arguments[1],method=prop(options,'method');
        const verb=!options?'GET':method?text(method.initializer):ts.isObjectLiteralExpression(options)&&!options.properties.some(ts.isSpreadAssignment)?'GET':null;
        if(verb)info.requests.push([location,verb.toUpperCase(),line(n)]);
      }
      if(ts.isPropertyAccessExpression(expr)){
        const receiver=name(expr.expression),verb=expr.name.text.toUpperCase();
        if(routers.has(receiver)&&location&&verbs.has(verb))info.handlers.push([receiver,verb,prefixAt(n)+location,line(n)]);
        if(routers.has(receiver)&&expr.name.text==='route'&&n.arguments[0]){
          const opts=n.arguments[0],url=text(prop(opts,'url')?.initializer),method=prop(opts,'method')?.initializer;
          const methods=method&&ts.isArrayLiteralExpression(method)?method.elements.map(text):[text(method)];
          for(const m of methods)if(url&&m&&verbs.has(m.toUpperCase()))info.handlers.push([receiver,m.toUpperCase(),prefixAt(n)+url,line(n)]);
        }
        const chained=expr.expression;
        if(verbs.has(verb)&&ts.isCallExpression(chained)&&ts.isPropertyAccessExpression(chained.expression)&&chained.expression.name.text==='route'&&routers.has(name(chained.expression.expression))){
          const url=text(chained.arguments[0]);
          if(url)info.handlers.push([name(chained.expression.expression),verb,url,line(n)]);
        }
        if(routers.has(receiver)&&expr.name.text==='register'){
          const plugin=n.arguments[0],opts=n.arguments[1];
          const prefix=text(prop(opts,'prefix')?.initializer)||'';
          if(name(plugin))info.mounts.push([prefix,name(plugin),line(n)]);
        }
        if(routers.has(receiver)&&expr.name.text==='use'){
          const router=n.arguments[location===null?0:1];
          if(name(router))info.mounts.push([location||'',name(router),line(n)]);
        }
        if(clients.has(receiver)&&location&&verbs.has(verb))info.requests.push([location,verb,line(n)]);
      }
    }
    if((ts.isJsxOpeningElement(n)||ts.isJsxSelfClosingElement(n))&&linkTags.has(name(n.tagName))){
      const href=n.attributes.properties.find(a=>a.name?.text==='href');
      const value=href?.initializer;
      const route=text(value)||text(value&&ts.isJsxExpression(value)?value.expression:null);
      if(route)info.links.push([route,line(n)]);
    }
    ts.forEachChild(n,visit);
  }
  visit(file);
  for(const [url,verb,n] of info.requests)
    if(/^https?:\/\//.test(url))facts.http.push([verb,url,n]);
  info.routers=[...routers];
};
