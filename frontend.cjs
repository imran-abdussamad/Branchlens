// Parse trusted input envelopes containing untrusted source. No project config,
// plugins, or source modules are loaded by this adapter.
const fs = require('node:fs');
const ts = require('./vendor/typescript.cjs');
const printer = ts.createPrinter({removeComments: true});
function extract({path, source}) {
  const file = ts.createSourceFile(path, source, ts.ScriptTarget.Latest, true);
  if (file.parseDiagnostics.length) return null;
  const facts = {modules: [], invokes: [], unresolved: [], calls: [], definitions: {}, required: Object.create(null), call_arguments: Object.create(null), routes: [], http: []};
  const line = pos => file.getLineAndCharacterOfPosition(pos).line + 1;
  const start = node => line(node.getStart(file));
  const print = node => node ? printer.printNode(ts.EmitHint.Unspecified, node, file) : '';
  function add(literal, kind, bindings = []) {
    if (literal && ts.isStringLiteralLike(literal))
      facts.modules.push([literal.text, start(literal), kind, bindings]);
  }
  facts.closed_exports=file.statements.every(n=>ts.isFunctionDeclaration(n)||ts.isInterfaceDeclaration(n)||ts.isTypeAliasDeclaration(n)||ts.isEmptyStatement(n));
  facts.star_lines=[];
  facts.pure_barrel=file.statements.length>0 && file.statements.every(n=>ts.isExportDeclaration(n)&&n.moduleSpecifier);
  function callable(node) {
    return JSON.stringify([node.typeParameters?.map(print) || [], node.parameters.map(print), print(node.type)]);
  }
  for (const node of file.statements) {
    if (ts.isImportDeclaration(node)) {
      const clause = node.importClause;
      const bindings = [];
      if (clause?.name) bindings.push([clause.name.text, 'default']);
      if (clause?.namedBindings && !clause.isTypeOnly) {
        const names = clause.namedBindings;
        if (ts.isNamespaceImport(names)) bindings.push([names.name.text, '*']);
        else for (const el of names.elements)
          if (!el.isTypeOnly) bindings.push([el.name.text, (el.propertyName || el.name).text]);
      }
      add(node.moduleSpecifier, clause?.isTypeOnly ? 'imports type from' : 'imports', bindings);
    }
    if (ts.isExportDeclaration(node)) {
      if(!node.exportClause && node.moduleSpecifier)facts.star_lines.push(start(node.moduleSpecifier));
      const elements=node.exportClause && ts.isNamedExports(node.exportClause)?node.exportClause.elements:[];
      add(node.moduleSpecifier,'re-exports',elements.map(el=>[el.name.text,(el.propertyName||el.name).text]));
    }
    if (!node.modifiers?.some(m => m.kind === ts.SyntaxKind.ExportKeyword)) continue;
    function define(key, sig, decl) {
      Object.defineProperty(facts.definitions,key,{value:[sig,start(decl),line(decl.end)], configurable:true, enumerable:true});
    }
    if (ts.isFunctionDeclaration(node) && node.body && !node.parameters.some(p=>p.name.getText(file)==='this')) {
      const name=node.modifiers.some(m=>m.kind===ts.SyntaxKind.DefaultKeyword)?'default':node.name?.text;
      if(name && /\.(tsx?|mts|cts)$/.test(path))
        facts.required[name]=node.parameters.filter(p=>!p.questionToken&&!p.initializer&&!p.dotDotDotToken).length;
    }
    if (ts.isFunctionDeclaration(node))
      define(node.modifiers.some(m => m.kind===ts.SyntaxKind.DefaultKeyword) ? 'default' : node.name?.text || 'default',callable(node),node);
    if (ts.isVariableStatement(node)) for (const decl of node.declarationList.declarations) {
      if (!ts.isIdentifier(decl.name)) continue;
      const init=decl.initializer;
      define(decl.name.text, init && (ts.isArrowFunction(init)||ts.isFunctionExpression(init)) ? callable(init) : 'value '+print(decl.type),decl);
    }
    if (ts.isInterfaceDeclaration(node)||ts.isTypeAliasDeclaration(node)) define(node.name.text,print(node),node);
    if (ts.isClassDeclaration(node)) define(node.modifiers.some(m=>m.kind===ts.SyntaxKind.DefaultKeyword)?'default':node.name.text,'class',node);
  }
  function isParameter(node,root){
    const contains=(binding)=>ts.isIdentifier(binding)?binding.text===root:binding.elements?.some(el=>el.name && contains(el.name));
    for(let p=node.parent;p;p=p.parent){
      if(p.parameters?.some(param=>contains(param.name)))return true;
    }
    return false;
  }
  function visit(node) {
    if (ts.isCallExpression(node)) {
      const expr = node.expression;
      if ((expr.kind===ts.SyntaxKind.ImportKeyword || ts.isIdentifier(expr)&&expr.text==='require') && node.arguments[0] && !ts.isStringLiteralLike(node.arguments[0]))
        facts.unresolved.push([start(expr),'Computed module target']);
      if (!node.arguments.some(ts.isSpreadElement) && (ts.isIdentifier(expr)||ts.isPropertyAccessExpression(expr))) {
        const lineNumber=start(expr);
        (facts.call_arguments[lineNumber] ||= []).push([expr.getText(file),node.arguments.length]);
      }
      if (expr.kind===ts.SyntaxKind.ImportKeyword) add(node.arguments[0],'loads');
      else if (ts.isIdentifier(expr) && expr.text==='require') add(node.arguments[0],'requires');
      else if (ts.isIdentifier(expr) && !isParameter(node,expr.text)) facts.invokes.push([expr.text,'',start(expr)]);
      else if (ts.isPropertyAccessExpression(expr) && ts.isIdentifier(expr.expression) && !isParameter(node,expr.expression.text))
        facts.invokes.push([expr.expression.text,expr.name.text,start(expr)]);
    } else if (ts.isJsxOpeningElement(node)||ts.isJsxSelfClosingElement(node)) {
      if (ts.isIdentifier(node.tagName)) facts.invokes.push([node.tagName.text,'',start(node.tagName)]);
    }
    ts.forEachChild(node,visit);
  }
  visit(file);
  require('./framework.cjs')(ts,file,facts);
  return facts;
}
const batch=JSON.parse(fs.readFileSync(0,'utf8'));
process.stdout.write(JSON.stringify(batch.map(item => {
  try {return extract(item);} catch (e) {if(e instanceof RangeError)return null;throw e;}
})));
