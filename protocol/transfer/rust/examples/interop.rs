//! Protocolo de teste via stdin, sem senhas em argumentos de processo.
use base64::{Engine as _, engine::general_purpose::STANDARD};
use serde_json::{Value, json};
use std::io::{self, Read};
use vectora_transfer::{Kind, export, inspect};

fn main() {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).unwrap();
    let request: Value = serde_json::from_str(&input).unwrap();
    let kind = match request["kind"].as_str().unwrap() {
        "config" => Kind::Config,
        "users" => Kind::Users,
        "data" => Kind::Data,
        _ => panic!("tipo inválido"),
    };
    let password = request["password"].as_str();
    let result = if request["operation"] == "export" {
        export(kind, &request["payload"], password, "test")
            .map(|bytes| json!({"file": STANDARD.encode(bytes)}))
    } else {
        let bytes = STANDARD.decode(request["file"].as_str().unwrap()).unwrap();
        inspect(&bytes, kind, password).map(|payload| json!({"payload": payload}))
    };
    println!("{}", result.unwrap());
}
